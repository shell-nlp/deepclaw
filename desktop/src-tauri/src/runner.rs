use std::collections::{HashMap, HashSet};
use std::future::Future;
use std::pin::Pin;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use serde_json::{json, Value};
use tokio::sync::mpsc;
use tokio::task::JoinHandle;
use tokio_tungstenite::connect_async_with_config;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::http::HeaderValue;
use tokio_tungstenite::tungstenite::protocol::WebSocketConfig;
use tokio_tungstenite::tungstenite::Message;
use tokio_util::sync::CancellationToken;
use url::Url;

use crate::executor::{execute, now_ms};
use crate::journal::Journal;
use crate::permissions::{assert_permission, is_approval_mode, requires_approval, server_url};
use crate::protocol::{
    is_terminal, normalize_capabilities, Credentials, DesktopState, ExecuteTask, Policy,
    PolicyChange, TaskEvent,
};

pub type ChangedCallback = Arc<dyn Fn(DesktopState) + Send + Sync>;

#[derive(Clone, Debug, Default)]
pub struct PolicyPatch {
    pub enabled: Option<bool>,
    pub allow_write: Option<bool>,
    pub allow_command: Option<bool>,
    pub approval_mode: Option<String>,
    pub roots: Option<Vec<String>>,
    pub capabilities: Option<Vec<String>>,
    pub tools: Option<Vec<String>>,
}

impl From<PolicyChange> for PolicyPatch {
    fn from(change: PolicyChange) -> Self {
        Self {
            enabled: change.enabled,
            allow_write: change.allow_write,
            allow_command: change.allow_command,
            approval_mode: change.approval_mode,
            roots: None,
            capabilities: None,
            tools: change.tools,
        }
    }
}

struct Inner {
    policy: Policy,
    credentials: Option<Credentials>,
    connected: bool,
    error: String,
    socket_tx: Option<mpsc::UnboundedSender<String>>,
    event_sent: HashSet<String>,
    working: bool,
    controllers: HashMap<String, CancellationToken>,
    closed: bool,
    retry: u32,
    connection_task: Option<JoinHandle<()>>,
}

pub struct Runner {
    journal: Arc<Journal>,
    changed: ChangedCallback,
    inner: Mutex<Inner>,
}

impl Runner {
    pub fn new(journal: Arc<Journal>, changed: ChangedCallback) -> Self {
        let mut policy = journal.boot();
        let normalized_capabilities = normalize_capabilities(&policy.capabilities);
        if policy.capabilities != normalized_capabilities {
            policy.capabilities = normalized_capabilities;
            let _ = journal.set_policy(&policy);
        }
        Self {
            journal,
            changed,
            inner: Mutex::new(Inner {
                policy,
                credentials: None,
                connected: false,
                error: String::new(),
                socket_tx: None,
                event_sent: HashSet::new(),
                working: false,
                controllers: HashMap::new(),
                closed: false,
                retry: 0,
                connection_task: None,
            }),
        }
    }

    pub fn journal(&self) -> Arc<Journal> {
        self.journal.clone()
    }

    pub fn policy(&self) -> Policy {
        self.inner.lock().unwrap().policy.clone()
    }

    pub fn credentials(&self) -> Option<Credentials> {
        self.inner.lock().unwrap().credentials.clone()
    }

    pub fn clear_credentials(&self) {
        self.inner.lock().unwrap().credentials = None;
    }

    pub fn set_error(&self, message: String) {
        self.inner.lock().unwrap().error = message;
    }

    pub fn notify_changed(&self) {
        let state = self.state();
        (self.changed)(state);
    }

    pub fn state(&self) -> DesktopState {
        let (server, name, paired, connected, policy, error) = {
            let inner = self.inner.lock().unwrap();
            (
                inner
                    .credentials
                    .as_ref()
                    .map(|item| item.server.clone())
                    .unwrap_or_default(),
                inner
                    .credentials
                    .as_ref()
                    .map(|item| item.name.clone())
                    .unwrap_or_default(),
                inner.credentials.is_some(),
                inner.connected,
                inner.policy.clone(),
                inner.error.clone(),
            )
        };
        DesktopState {
            server,
            name,
            paired,
            connected,
            policy,
            tasks: self.journal.tasks(),
            error,
        }
    }

    /// 使用设备专用凭据建立连接。
    pub fn start(self: &Arc<Self>, credentials: Credentials) -> Result<(), String> {
        let origin = server_url(&credentials.server)?;
        let credentials = Credentials {
            server: origin,
            ..credentials
        };
        let old_task = {
            let mut inner = self.inner.lock().unwrap();
            inner.credentials = Some(credentials);
            inner.closed = false;
            inner.retry = 0;
            inner.connection_task.take()
        };
        if let Some(task) = old_task {
            task.abort();
        }
        let runner = self.clone();
        let handle = tokio::spawn(async move {
            runner.connect_loop().await;
        });
        let mut inner = self.inner.lock().unwrap();
        if inner.closed {
            handle.abort();
        } else {
            inner.connection_task = Some(handle);
        }
        Ok(())
    }

    async fn connect_loop(self: Arc<Self>) {
        loop {
            let (credentials, closed) = {
                let inner = self.inner.lock().unwrap();
                (inner.credentials.clone(), inner.closed)
            };
            let Some(credentials) = credentials else {
                break;
            };
            if closed {
                break;
            }
            let close_code = match self.connect_once(&credentials).await {
                Ok(code) => code,
                Err(_) => {
                    self.set_error("连接失败，请检查服务器地址和网络".to_string());
                    self.notify_changed();
                    None
                }
            };
            let (old_retry, was_closed) = {
                let mut inner = self.inner.lock().unwrap();
                inner.connected = false;
                inner.socket_tx = None;
                inner.event_sent.clear();
                let old_retry = inner.retry;
                inner.retry = inner.retry.saturating_add(1);
                (old_retry, inner.closed)
            };
            let _ = self.update_policy(PolicyPatch {
                enabled: Some(false),
                ..Default::default()
            });
            let should_stop = {
                let mut inner = self.inner.lock().unwrap();
                if close_code == Some(4401) {
                    inner.error = "设备已解绑，请重新配对".to_string();
                    inner.closed = true;
                } else {
                    inner.error = "连接已断开，本机访问已关闭".to_string();
                }
                inner.closed || was_closed
            };
            self.notify_changed();
            if should_stop {
                break;
            }
            let delay = 1000u64.saturating_mul(1u64 << old_retry.min(5)).min(30000);
            tokio::time::sleep(Duration::from_millis(delay)).await;
        }
    }

    async fn connect_once(
        self: &Arc<Self>,
        credentials: &Credentials,
    ) -> Result<Option<u16>, String> {
        let mut url = Url::parse(&credentials.server).map_err(|error| error.to_string())?;
        let scheme = if url.scheme() == "https" { "wss" } else { "ws" };
        url.set_scheme(scheme)
            .map_err(|_| "服务器地址不合法".to_string())?;
        url.set_path("/api/devices/connect");
        url.set_query(None);
        url.set_fragment(None);
        let mut request = url
            .as_str()
            .into_client_request()
            .map_err(|error| error.to_string())?;
        request.headers_mut().insert(
            "Authorization",
            HeaderValue::from_str(&format!("Bearer {}", credentials.token))
                .map_err(|_| "设备凭据不合法".to_string())?,
        );
        let mut config = WebSocketConfig::default();
        config.max_message_size = Some(2_097_152);
        config.max_frame_size = Some(2_097_152);
        let (stream, _) = tokio::time::timeout(
            Duration::from_secs(10),
            connect_async_with_config(request, Some(config), false),
        )
        .await
        .map_err(|_| "连接超时".to_string())?
        .map_err(|error| error.to_string())?;
        let (mut sink, mut stream) = stream.split();
        let (tx, mut rx) = mpsc::unbounded_channel::<String>();
        {
            let mut inner = self.inner.lock().unwrap();
            inner.socket_tx = Some(tx.clone());
        }
        let mut close_code: Option<u16> = None;
        let mut heartbeat = tokio::time::interval(Duration::from_secs(10));
        heartbeat.tick().await;
        loop {
            tokio::select! {
                incoming = stream.next() => {
                    match incoming {
                        Some(Ok(Message::Text(text))) => {
                            let parsed = serde_json::from_str::<Value>(&text);
                            let result = match parsed {
                                Ok(message) => self.handle_message(message).await,
                                Err(_) => Err("连接协议错误，请检查客户端与服务端版本".to_string()),
                            };
                            if let Err(message) = result {
                                self.set_error(message);
                                let _ = sink.send(Message::Close(None)).await;
                                break;
                            }
                        }
                        Some(Ok(Message::Close(frame))) => {
                            close_code = frame.map(|item| u16::from(item.code));
                            break;
                        }
                        Some(Ok(_)) => {}
                        Some(Err(_)) => break,
                        None => break,
                    }
                }
                outgoing = rx.recv() => {
                    match outgoing {
                        Some(text) => {
                            if sink.send(Message::Text(text.into())).await.is_err() {
                                break;
                            }
                        }
                        None => break,
                    }
                }
                _ = heartbeat.tick() => {
                    let connected = self.inner.lock().unwrap().connected;
                    if connected {
                        self.send_json(json!({ "type": "ping" }));
                        self.flush();
                    }
                }
            }
        }
        Ok(close_code)
    }

    async fn handle_message(self: &Arc<Self>, message: Value) -> Result<(), String> {
        let Some(object) = message.as_object() else {
            return Err("连接协议错误，请检查客户端与服务端版本".to_string());
        };
        let kind = object.get("type").and_then(Value::as_str).unwrap_or("");
        match kind {
            "welcome" => {
                let revision = object.get("revision").and_then(Value::as_i64).unwrap_or(0);
                {
                    let mut inner = self.inner.lock().unwrap();
                    inner.connected = true;
                    inner.retry = 0;
                    inner.error.clear();
                    inner.policy.revision = inner.policy.revision.max(revision) + 1;
                    let _ = self.journal.set_policy(&inner.policy);
                }
                self.send_policy();
                self.flush();
                self.notify_changed();
                Ok(())
            }
            "execute" => {
                validate_task_fields(object, "任务格式不合法")?;
                let task: ExecuteTask =
                    serde_json::from_value(message).map_err(|_| "任务格式不合法".to_string())?;
                self.accept(task);
                Ok(())
            }
            "cancel" => {
                let Some(task_id) = object.get("task_id").and_then(Value::as_str) else {
                    return Ok(());
                };
                if self.journal.task(task_id).is_none() {
                    validate_task_fields(object, "取消任务格式不合法")?;
                    let task = ExecuteTask {
                        kind: "execute".to_string(),
                        task_id: task_id.to_string(),
                        revision: object.get("revision").and_then(Value::as_i64).unwrap_or(0),
                        operation: object
                            .get("operation")
                            .and_then(Value::as_str)
                            .unwrap_or("")
                            .to_string(),
                        arguments: object.get("arguments").cloned().unwrap_or(Value::Null),
                        expires_at: object
                            .get("expires_at")
                            .and_then(|value| {
                                value
                                    .as_f64()
                                    .or_else(|| value.as_i64().map(|item| item as f64))
                            })
                            .unwrap_or(0.0),
                    };
                    self.journal.insert(&task, false);
                }
                self.cancel(task_id);
                Ok(())
            }
            "event_ack" => {
                let Some(task_id) = object.get("task_id").and_then(Value::as_str) else {
                    return Ok(());
                };
                let Some(sequence) = object.get("sequence").and_then(Value::as_i64) else {
                    return Ok(());
                };
                let _ = self.journal.ack(task_id, sequence);
                {
                    let mut inner = self.inner.lock().unwrap();
                    let prefix = format!("{}:", task_id);
                    inner.event_sent.retain(|key| {
                        if let Some(rest) = key.strip_prefix(&prefix) {
                            rest.parse::<i64>()
                                .map(|value| value > sequence)
                                .unwrap_or(true)
                        } else {
                            true
                        }
                    });
                }
                self.flush();
                Ok(())
            }
            _ => Ok(()),
        }
    }

    fn accept(self: &Arc<Self>, task: ExecuteTask) {
        let mode = self.policy().approval_mode;
        let automatic = !requires_approval(&task.operation, Some(&mode));
        if !self.journal.insert(&task, automatic) {
            self.flush();
            return;
        }
        if let Err(error) = assert_permission(&task, &self.policy(), now_ms()) {
            self.record(
                &task.task_id,
                "rejected",
                "",
                Some(json!({ "message": error })),
            );
            return;
        }
        self.record(
            &task.task_id,
            if automatic {
                "queued"
            } else {
                "awaiting_approval"
            },
            "",
            None,
        );
        let should_run = {
            let inner = self.inner.lock().unwrap();
            !inner.working && automatic
        };
        if should_run {
            let runner = self.clone();
            let id = task.task_id.clone();
            tokio::spawn(async move {
                if let Err(error) = runner.decide(&id, true).await {
                    if error != "请等待当前任务结束后再批准" {
                        runner.set_error(error);
                        runner.notify_changed();
                    }
                }
            });
        }
    }

    /// 变更权限先落本机并中止旧任务，再通知服务端。
    pub fn update_policy(&self, change: PolicyPatch) -> Result<(), String> {
        if let Some(mode) = &change.approval_mode {
            if !is_approval_mode(mode) {
                return Err("审批模式不合法".to_string());
            }
        }
        let (new_policy, error_to_set) = {
            let mut inner = self.inner.lock().unwrap();
            let old = inner.policy.clone();
            let mut policy = old.clone();
            if let Some(enabled) = change.enabled {
                policy.enabled = enabled;
            }
            if let Some(mode) = &change.approval_mode {
                policy.approval_mode = mode.clone();
            }
            if let Some(roots) = change.roots {
                policy.roots = roots;
            }
            if let Some(tools) = change.tools {
                policy.capabilities = normalize_capabilities(&tools);
            } else if let Some(capabilities) = change.capabilities {
                policy.capabilities = normalize_capabilities(&capabilities);
            }
            if let Some(allow_write) = change.allow_write {
                if allow_write {
                    for tool in ["write", "edit"] {
                        if !policy.capabilities.iter().any(|item| item == tool) {
                            policy.capabilities.push(tool.to_string());
                        }
                    }
                } else {
                    policy
                        .capabilities
                        .retain(|item| item != "write" && item != "edit");
                }
            }
            if let Some(allow_command) = change.allow_command {
                if allow_command {
                    if !policy.capabilities.iter().any(|item| item == "shell") {
                        policy.capabilities.push("shell".to_string());
                    }
                } else {
                    policy.capabilities.retain(|item| item != "shell");
                }
            }
            policy.revision = old.revision + 1;
            let mut error_to_set = None;
            if policy.enabled && (!inner.connected || policy.roots.is_empty()) {
                policy.enabled = false;
                error_to_set = Some("请先连接服务器并选择授权目录".to_string());
            }
            if let Some(message) = error_to_set.clone() {
                inner.error = message;
            }
            inner.policy = policy.clone();
            let _ = self.journal.set_policy(&policy);
            (policy, error_to_set)
        };
        let _ = new_policy;
        let _ = error_to_set;
        for task in self.journal.active() {
            self.cancel(&task.task.task_id);
        }
        self.send_policy();
        self.notify_changed();
        Ok(())
    }

    fn send_policy(&self) {
        let (connected, policy) = {
            let inner = self.inner.lock().unwrap();
            (inner.connected, inner.policy.clone())
        };
        if connected {
            self.send_json(json!({
                "type": "policy",
                "enabled": policy.enabled,
                "revision": policy.revision,
                "capabilities": policy.capabilities,
                "roots": policy.roots,
            }));
        }
    }

    /// 对不可变任务作出本机审批。
    pub fn decide(
        self: &Arc<Self>,
        id: &str,
        approve: bool,
    ) -> Pin<Box<dyn Future<Output = Result<(), String>> + Send>> {
        let runner = self.clone();
        let id = id.to_string();
        Box::pin(async move { runner.decide_inner(&id, approve).await })
    }

    async fn decide_inner(self: &Arc<Self>, id: &str, approve: bool) -> Result<(), String> {
        let Some(task) = self.journal.task(id) else {
            return Ok(());
        };
        if !matches!(task.status.as_str(), "awaiting_approval" | "queued") {
            return Ok(());
        }
        if !approve {
            self.record(
                id,
                "rejected",
                "",
                Some(json!({ "message": "用户在本机拒绝了此操作" })),
            );
            return Ok(());
        }
        {
            let inner = self.inner.lock().unwrap();
            if inner.working {
                return Err("请等待当前任务结束后再批准".to_string());
            }
        }
        if let Err(error) = assert_permission(&task.task, &self.policy(), now_ms()) {
            self.record(id, "rejected", "", Some(json!({ "message": error })));
            return Ok(());
        }
        let token = CancellationToken::new();
        {
            let mut inner = self.inner.lock().unwrap();
            if inner.working {
                return Err("请等待当前任务结束后再批准".to_string());
            }
            inner.working = true;
            inner.controllers.insert(id.to_string(), token.clone());
        }
        self.record(id, "running", "", None);

        let buffer = Arc::new(Mutex::new(String::new()));
        let stop_flush = Arc::new(AtomicBool::new(false));
        let timer = {
            let runner = self.clone();
            let timer_id = id.to_string();
            let timer_buffer = buffer.clone();
            let timer_stop = stop_flush.clone();
            tokio::spawn(async move {
                loop {
                    tokio::time::sleep(Duration::from_millis(150)).await;
                    if timer_stop.load(Ordering::SeqCst) {
                        break;
                    }
                    let chunk = {
                        let mut guard = timer_buffer.lock().unwrap();
                        std::mem::take(&mut *guard)
                    };
                    if !chunk.is_empty() {
                        runner.record(&timer_id, "running", &chunk, None);
                    }
                }
            })
        };

        let output_callback = {
            let runner = self.clone();
            let output_id = id.to_string();
            let output_buffer = buffer.clone();
            move |text: String| {
                let mut pending = text;
                loop {
                    let mut guard = output_buffer.lock().unwrap();
                    guard.push_str(&pending);
                    pending = String::new();
                    let length = guard.chars().count();
                    if length > 8000 {
                        let chunk: String = guard.chars().take(8000).collect();
                        let rest: String = guard.chars().skip(8000).collect();
                        *guard = rest;
                        drop(guard);
                        runner.record(&output_id, "running", &chunk, None);
                        continue;
                    }
                    break;
                }
            }
        };

        let policy_runner = self.clone();
        let result = execute(
            &task.task,
            move || policy_runner.policy(),
            token.clone(),
            output_callback,
        )
        .await;
        stop_flush.store(true, Ordering::SeqCst);
        timer.abort();
        let remaining = {
            let mut guard = buffer.lock().unwrap();
            std::mem::take(&mut *guard)
        };
        if !remaining.is_empty() {
            self.record(id, "running", &remaining, None);
        }

        let cancelled = token.is_cancelled();
        let (status, result_value) = match result {
            Ok(value) => {
                let failed = value
                    .get("exit_code")
                    .map(|item| item.as_i64() != Some(0))
                    .unwrap_or(false);
                let status = if cancelled {
                    "cancelled"
                } else if failed {
                    "failed"
                } else {
                    "succeeded"
                };
                (status, value)
            }
            Err(error) => {
                let status = if cancelled { "cancelled" } else { "failed" };
                (status, json!({ "message": error }))
            }
        };
        self.record(id, status, "", Some(result_value));

        {
            let mut inner = self.inner.lock().unwrap();
            inner.controllers.remove(id);
            inner.working = false;
        }
        self.notify_changed();

        let next = self
            .journal
            .active()
            .into_iter()
            .find(|item| item.status == "queued");
        if let Some(next) = next {
            let runner = self.clone();
            let next_id = next.task.task_id.clone();
            tokio::spawn(async move {
                if let Err(error) = runner.decide(&next_id, true).await {
                    if error != "请等待当前任务结束后再批准" {
                        runner.set_error(error);
                        runner.notify_changed();
                    }
                }
            });
        }
        Ok(())
    }

    /// 取消任务，运行中等待实际退出再报告。
    pub fn cancel(&self, id: &str) {
        let Some(task) = self.journal.task(id) else {
            return;
        };
        if is_terminal(&task.status) {
            return;
        }
        let token = {
            let inner = self.inner.lock().unwrap();
            inner.controllers.get(id).cloned()
        };
        if let Some(token) = token {
            token.cancel();
        } else {
            self.record(
                id,
                "cancelled",
                "",
                Some(json!({ "message": "任务已取消，未执行" })),
            );
        }
    }

    fn record(&self, id: &str, status: &str, output: &str, result: Option<Value>) {
        if self.journal.event(id, status, output, result).is_ok() {
            self.flush();
            self.notify_changed();
        }
    }

    fn flush(&self) {
        let connected = {
            let inner = self.inner.lock().unwrap();
            inner.connected && inner.socket_tx.is_some()
        };
        if !connected {
            return;
        }
        let pending: Vec<TaskEvent> = self.journal.pending();
        let mut messages = Vec::new();
        {
            let mut inner = self.inner.lock().unwrap();
            for event in pending {
                let key = format!("{}:{}", event.task_id, event.sequence);
                if !inner.event_sent.contains(&key) {
                    inner.event_sent.insert(key);
                    if let Ok(text) = serde_json::to_string(&event) {
                        messages.push(text);
                    }
                }
            }
        }
        for message in messages {
            self.send_text(message);
        }
    }

    fn send_json(&self, message: Value) {
        if let Ok(text) = serde_json::to_string(&message) {
            self.send_text(text);
        }
    }

    fn send_text(&self, message: String) {
        let sender = {
            let inner = self.inner.lock().unwrap();
            inner.socket_tx.clone()
        };
        if let Some(sender) = sender {
            let _ = sender.send(message);
        }
    }

    /// 停止连接并取消本机任务。
    pub fn stop(&self) {
        let task = {
            let mut inner = self.inner.lock().unwrap();
            inner.closed = true;
            inner.connected = false;
            inner.socket_tx = None;
            inner.connection_task.take()
        };
        if let Some(task) = task {
            task.abort();
        }
        let _ = self.update_policy(PolicyPatch {
            enabled: Some(false),
            ..Default::default()
        });
        self.notify_changed();
    }

    /// 退出前等待本机进程实际终止。
    pub async fn shutdown(&self) {
        self.stop();
        let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
        loop {
            let pending = {
                let inner = self.inner.lock().unwrap();
                !inner.controllers.is_empty()
            };
            if !pending || tokio::time::Instant::now() >= deadline {
                break;
            }
            tokio::time::sleep(Duration::from_millis(25)).await;
        }
    }
}

fn validate_task_fields(
    object: &serde_json::Map<String, Value>,
    message: &str,
) -> Result<(), String> {
    let task_id = object
        .get("task_id")
        .and_then(Value::as_str)
        .filter(|value| {
            value.len() == 64
                && value
                    .bytes()
                    .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        })
        .ok_or_else(|| message.to_string())?;
    let _ = task_id;
    if !object
        .get("revision")
        .map(Value::is_number)
        .unwrap_or(false)
    {
        return Err(message.to_string());
    }
    if !object
        .get("expires_at")
        .map(Value::is_number)
        .unwrap_or(false)
    {
        return Err(message.to_string());
    }
    match object.get("arguments") {
        Some(Value::Object(_)) => Ok(()),
        _ => Err(message.to_string()),
    }
}
