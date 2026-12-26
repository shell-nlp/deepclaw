use std::net::SocketAddr;
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use serde_json::{json, Value};
use tempfile::TempDir;
use tokio::net::TcpListener;
use tokio::sync::mpsc;
use tokio::task::JoinHandle;
use tokio_tungstenite::accept_hdr_async;
use tokio_tungstenite::tungstenite::handshake::server::{ErrorResponse, Request, Response};
use tokio_tungstenite::tungstenite::protocol::frame::coding::CloseCode;
use tokio_tungstenite::tungstenite::protocol::frame::Utf8Bytes;
use tokio_tungstenite::tungstenite::protocol::{CloseFrame, Message};

use deepclaw_desktop_lib::executor::now_ms;
use deepclaw_desktop_lib::journal::Journal;
use deepclaw_desktop_lib::permissions::{
    assert_permission, authorized_path, requires_approval, server_url, validate_policy_change,
};
use deepclaw_desktop_lib::protocol::{Credentials, ExecuteTask, Policy};
use deepclaw_desktop_lib::runner::{ChangedCallback, PolicyPatch, Runner};

fn tid(id: &str) -> String {
    id.repeat(64)
}

fn task(operation: &str, args: Value, id: &str, revision: i64) -> ExecuteTask {
    ExecuteTask {
        kind: "execute".to_string(),
        task_id: tid(id),
        revision,
        operation: operation.to_string(),
        arguments: args,
        expires_at: now_ms() as f64 / 1000.0 + 60.0,
    }
}

fn full_policy(root: &Path) -> Policy {
    Policy {
        enabled: true,
        revision: 7,
        capabilities: vec![
            "files.read".to_string(),
            "files.write".to_string(),
            "command.run".to_string(),
        ],
        roots: vec![root.to_string_lossy().to_string()],
        approval_mode: "confirm".to_string(),
    }
}

fn real(path: &Path) -> String {
    let text = std::fs::canonicalize(path)
        .unwrap()
        .to_string_lossy()
        .to_string();
    text.strip_prefix(r"\\?\")
        .map(str::to_string)
        .unwrap_or(text)
}

async fn wait_until<F: FnMut() -> bool>(mut check: F) {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(10);
    while !check() {
        if tokio::time::Instant::now() >= deadline {
            panic!("等待状态超时");
        }
        tokio::time::sleep(Duration::from_millis(15)).await;
    }
}

#[cfg(windows)]
fn link_dir(target: &Path, link: &Path) {
    let status = std::process::Command::new("cmd")
        .args(["/C", "mklink", "/J"])
        .arg(link)
        .arg(target)
        .status()
        .expect("run mklink");
    assert!(status.success(), "创建目录联接失败");
}

#[cfg(not(windows))]
fn link_dir(target: &Path, link: &Path) {
    std::os::unix::fs::symlink(target, link).expect("create symlink");
}

#[cfg(windows)]
fn node_command(script: &str) -> (String, Vec<String>) {
    (
        "node".to_string(),
        vec!["-e".to_string(), script.to_string()],
    )
}

#[cfg(not(windows))]
fn shell_command(script: &str) -> (String, Vec<String>) {
    ("sh".to_string(), vec!["-c".to_string(), script.to_string()])
}

/// 在命令工作目录下追加文本到文件。
fn append_command(_cwd: &str, filename: &str, text: &str) -> (String, Vec<String>) {
    #[cfg(windows)]
    {
        node_command(&format!(
            "require(\"fs\").appendFileSync(\"{}\",\"{}\")",
            filename, text
        ))
    }
    #[cfg(not(windows))]
    {
        shell_command(&format!("printf '%s' '{}' >> {}", text, filename))
    }
}

/// 输出一段文本后持续运行的命令，用于测试取消与降级。
fn slow_output_command(text: &str) -> (String, Vec<String>) {
    #[cfg(windows)]
    {
        node_command(&format!(
            "process.stdout.write(\"{}\");setInterval(()=>{{}},100)",
            text
        ))
    }
    #[cfg(not(windows))]
    {
        shell_command(&format!("printf '%s' '{}'; sleep 30", text))
    }
}

/// 延迟后写入 count.txt 与 order.txt 的命令，用于测试顺序执行。
fn delayed_order_command() -> (String, Vec<String>) {
    #[cfg(windows)]
    {
        node_command(
            "setTimeout(()=>{require(\"fs\").appendFileSync(\"count.txt\",\"1\");require(\"fs\").appendFileSync(\"order.txt\",\"1\")},200)",
        )
    }
    #[cfg(not(windows))]
    {
        shell_command("sleep 0.2; printf '1' >> count.txt; printf '1' >> order.txt")
    }
}

// ---------------------------------------------------------------------------
// 权限与协议纯函数
// ---------------------------------------------------------------------------

#[test]
fn approval_matrix_and_policy_change_validation() {
    for mode in [Some("confirm"), Some("auto"), None, Some("unknown")] {
        for operation in ["read", "grep", "find", "ls"] {
            assert!(!requires_approval(operation, mode));
        }
        assert!(!requires_approval("read_file", mode));
        assert!(!requires_approval("list_files", mode));
        for operation in ["write", "edit"] {
            assert_eq!(requires_approval(operation, mode), mode != Some("auto"));
        }
        assert_eq!(requires_approval("shell", mode), mode != Some("auto"));
        assert_eq!(requires_approval("write_file", mode), mode != Some("auto"));
        assert_eq!(requires_approval("run_command", mode), mode != Some("auto"));
    }
    let change = validate_policy_change(&json!({ "approvalMode": "auto", "allowCommand": false }))
        .expect("合法修改应通过");
    assert_eq!(
        serde_json::to_value(&change).unwrap(),
        json!({ "approvalMode": "auto", "allowCommand": false })
    );
    for invalid in [
        json!(null),
        json!([]),
        json!({ "approvalMode": "files" }),
        json!({ "approvalMode": true }),
        json!({ "enabled": "true" }),
        json!({ "roots": ["C:\\"] }),
        json!({ "tools": ["unknown"] }),
        json!({ "tools": ["read", "read"] }),
        json!({ "tools": ["read", 1] }),
    ] {
        let error = validate_policy_change(&invalid).expect_err("非法修改应被拒绝");
        assert!(error.contains("不合法"), "unexpected error: {error}");
    }
}

#[test]
fn runner_normalizes_legacy_journal_capabilities_on_startup() {
    let dir = tempfile::tempdir().unwrap();
    let journal = Arc::new(Journal::open(&dir.path().join("device.db")).unwrap());
    journal
        .set_policy(&Policy {
            enabled: false,
            revision: 3,
            capabilities: vec![
                "files.read".to_string(),
                "files.write".to_string(),
                "command.run".to_string(),
            ],
            roots: Vec::new(),
            approval_mode: "confirm".to_string(),
        })
        .unwrap();
    let runner = Runner::new(journal.clone(), Arc::new(|_| {}));
    assert_eq!(
        runner.policy().capabilities,
        vec!["read", "write", "edit", "shell", "grep", "find", "ls"]
    );
    assert_eq!(journal.policy().capabilities, runner.policy().capabilities);
}

#[test]
fn permission_checks_cover_switch_revision_capability_and_expiry() {
    let dir = tempfile::tempdir().unwrap();
    let policy = full_policy(dir.path());
    for operation in ["read", "grep", "find", "ls", "write", "edit", "shell"] {
        let item = task(operation, json!({}), operation, 7);
        assert!(
            assert_permission(&item, &policy, now_ms()).is_ok(),
            "operation={operation}"
        );
    }
    let read = task("read_file", json!({}), "a", 7);
    assert!(assert_permission(&read, &policy, now_ms()).is_ok());

    let disabled = Policy {
        enabled: false,
        ..policy.clone()
    };
    let error = assert_permission(&read, &disabled, now_ms()).unwrap_err();
    assert!(error.contains("关闭"), "unexpected error: {error}");

    let changed = Policy {
        revision: 8,
        ..policy.clone()
    };
    let error = assert_permission(&read, &changed, now_ms()).unwrap_err();
    assert!(error.contains("变更"), "unexpected error: {error}");

    let limited = Policy {
        capabilities: vec!["files.read".to_string()],
        ..policy.clone()
    };
    let write = task("write_file", json!({}), "b", 7);
    let error = assert_permission(&write, &limited, now_ms()).unwrap_err();
    assert!(error.contains("未授权"), "unexpected error: {error}");

    let unknown = task("format_disk", json!({}), "c", 7);
    let error = assert_permission(&unknown, &policy, now_ms()).unwrap_err();
    assert!(error.contains("未授权"), "unexpected error: {error}");

    let mut expired = task("read_file", json!({}), "d", 7);
    expired.expires_at = now_ms() as f64 / 1000.0 - 1.0;
    let error = assert_permission(&expired, &policy, now_ms()).unwrap_err();
    assert!(error.contains("过期"), "unexpected error: {error}");
}

#[tokio::test]
async fn authorized_path_enforces_roots_and_links() {
    let dir = tempfile::tempdir().unwrap();
    let allowed = dir.path().join("allowed");
    let outside = dir.path().join("allowed-extra");
    std::fs::create_dir(&allowed).unwrap();
    std::fs::create_dir(&outside).unwrap();
    let ok_file = allowed.join("ok.txt");
    std::fs::write(&ok_file, "你好").unwrap();
    let escape = allowed.join("escape");
    link_dir(&outside, &escape);
    let roots = vec![allowed.to_string_lossy().to_string()];

    let resolved = authorized_path(&ok_file.to_string_lossy(), &roots, false)
        .await
        .expect("允许目录内文件应通过");
    assert_eq!(resolved, real(&ok_file));

    let error = authorized_path(&outside.to_string_lossy(), &roots, false)
        .await
        .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let error = authorized_path(&escape.to_string_lossy(), &roots, false)
        .await
        .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let error = authorized_path("../other", &roots, false)
        .await
        .unwrap_err();
    assert!(error.contains("绝对路径"), "unexpected error: {error}");

    let new_file = allowed.join("new.txt");
    let resolved = authorized_path(&new_file.to_string_lossy(), &roots, true)
        .await
        .expect("写入允许目录内新文件应通过");
    assert_eq!(
        resolved,
        Path::new(&real(&allowed)).join("new.txt").to_string_lossy()
    );
    let error = authorized_path(&new_file.to_string_lossy(), &roots, false)
        .await
        .unwrap_err();
    assert!(error.contains("不存在"), "unexpected error: {error}");

    let outside_new = dir.path().join("escape-new.txt");
    let error = authorized_path(&outside_new.to_string_lossy(), &roots, true)
        .await
        .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let through_link = escape.join("through-link.txt");
    let error = authorized_path(&through_link.to_string_lossy(), &roots, true)
        .await
        .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let with_nul = format!("{}\0x", ok_file.to_string_lossy());
    let error = authorized_path(&with_nul, &roots, false).await.unwrap_err();
    assert!(error.contains("绝对路径"), "unexpected error: {error}");
}

#[test]
fn server_url_requires_https_and_normalizes() {
    let error = server_url("http://example.com").unwrap_err();
    assert!(error.contains("HTTPS"), "unexpected error: {error}");
    let error = server_url("http://127.0.0.2:5011").unwrap_err();
    assert!(error.contains("HTTPS"), "unexpected error: {error}");
    assert_eq!(
        server_url("http://127.0.0.1:5011").unwrap(),
        "http://127.0.0.1:5011"
    );
    assert_eq!(
        server_url("http://localhost:7869").unwrap(),
        "http://localhost:7869"
    );
    assert_eq!(
        server_url("http://[::1]:7869").unwrap(),
        "http://[::1]:7869"
    );
    assert_eq!(
        server_url("https://workspace.example.org").unwrap(),
        "https://workspace.example.org"
    );
    assert_eq!(
        server_url("https://Example.COM:443/").unwrap(),
        "https://example.com"
    );
    assert_eq!(
        server_url("http://127.0.0.1:80/").unwrap(),
        "http://127.0.0.1"
    );
    for invalid in [
        "https://example.com/path",
        "https://user:pass@example.com",
        "https://user@example.com",
        "https://example.com/?x=1",
        "https://example.com/#frag",
        "not a url",
        "",
    ] {
        let error = server_url(invalid).unwrap_err();
        assert!(
            error.contains("路径") || error.contains("有效"),
            "unexpected error: {error}"
        );
    }
}

// ---------------------------------------------------------------------------
// Journal 持久化与重启隔离
// ---------------------------------------------------------------------------

#[test]
fn journal_boot_disables_access_and_isolates_restart() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("device.db");
    let journal = Journal::open(&file).unwrap();
    journal.set_policy(&full_policy(dir.path())).unwrap();
    let running = task("run_command", json!({}), "a", 7);
    assert!(journal.insert(&running, true));
    assert!(!journal.insert(&running, true));
    let queued = task("write_file", json!({}), "b", 7);
    assert!(journal.insert(&queued, true));
    let waiting = task("run_command", json!({}), "c", 7);
    assert!(journal.insert(&waiting, false));
    let running_id = running.task_id.clone();
    journal
        .event(&running_id, "running", "一次输出", None)
        .unwrap();
    drop(journal);

    let journal = Journal::open(&file).unwrap();
    let booted = journal.boot();
    assert!(!booted.enabled);
    assert_eq!(booted.revision, 8);
    let saved = journal.task(&running_id).unwrap();
    assert_eq!(saved.status, "uncertain");
    assert_eq!(saved.output, "一次输出");
    assert_eq!(journal.task(&queued.task_id).unwrap().status, "cancelled");
    assert_eq!(journal.task(&waiting.task_id).unwrap().status, "cancelled");
    let pending = journal.pending();
    assert_eq!(
        pending
            .iter()
            .filter(|event| event.task_id == running_id)
            .map(|event| event.sequence)
            .collect::<Vec<_>>(),
        vec![1, 2]
    );
    journal.ack(&running_id, 2).unwrap();
    assert!(!journal
        .pending()
        .iter()
        .any(|event| event.task_id == running_id));
    drop(journal);
}

#[test]
fn journal_boot_defaults_to_confirm_and_keeps_switch_disabled() {
    let dir = tempfile::tempdir().unwrap();
    let journal = Journal::open(&dir.path().join("device.db")).unwrap();
    let root = dir.path().to_string_lossy().to_string();
    journal
        .set_json(
            "policy",
            &json!({
                "enabled": true,
                "revision": 1,
                "roots": [root],
                "capabilities": ["files.read"]
            }),
        )
        .unwrap();
    let booted = journal.boot();
    assert_eq!(booted.approval_mode, "confirm");
    assert!(!booted.enabled);

    let mut saved = booted.clone();
    saved.enabled = true;
    saved.approval_mode = "auto".to_string();
    journal.set_policy(&saved).unwrap();
    let rebooted = journal.boot();
    assert!(!rebooted.enabled);
    assert_eq!(rebooted.approval_mode, "auto");

    let mut unknown = rebooted.clone();
    unknown.approval_mode = "unknown".to_string();
    journal.set_policy(&unknown).unwrap();
    assert_eq!(journal.boot().approval_mode, "confirm");
}

// ---------------------------------------------------------------------------
// 本地回环 WebSocket 服务替身
// ---------------------------------------------------------------------------

enum ServerCommand {
    Text(Value),
    Close(Option<u16>),
}

#[allow(dead_code)]
struct WsServer {
    addr: SocketAddr,
    auth: Arc<Mutex<Option<String>>>,
    accepted: Arc<AtomicUsize>,
    out_tx: mpsc::UnboundedSender<ServerCommand>,
    in_rx: mpsc::UnboundedReceiver<Value>,
    handle: JoinHandle<()>,
}

impl WsServer {
    async fn bind(auto_ack: bool) -> WsServer {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let auth = Arc::new(Mutex::new(None));
        let accepted = Arc::new(AtomicUsize::new(0));
        let (out_tx, out_rx) = mpsc::unbounded_channel();
        let (in_tx, in_rx) = mpsc::unbounded_channel();
        let handle = tokio::spawn(server_loop(
            listener,
            auth.clone(),
            accepted.clone(),
            auto_ack,
            out_rx,
            in_tx,
        ));
        WsServer {
            addr,
            auth,
            accepted,
            out_tx,
            in_rx,
            handle,
        }
    }

    fn send(&self, message: Value) {
        let _ = self.out_tx.send(ServerCommand::Text(message));
    }

    fn close(&self, code: Option<u16>) {
        let _ = self.out_tx.send(ServerCommand::Close(code));
    }

    fn abort(&self) {
        self.handle.abort();
    }
}

async fn server_loop(
    listener: TcpListener,
    auth: Arc<Mutex<Option<String>>>,
    accepted: Arc<AtomicUsize>,
    auto_ack: bool,
    mut out_rx: mpsc::UnboundedReceiver<ServerCommand>,
    in_tx: mpsc::UnboundedSender<Value>,
) {
    loop {
        let Ok((stream, _)) = listener.accept().await else {
            break;
        };
        accepted.fetch_add(1, Ordering::SeqCst);
        let auth_slot = auth.clone();
        let Ok(ws) = accept_hdr_async(stream, move |request: &Request, response: Response| {
            let header = request
                .headers()
                .get("authorization")
                .and_then(|value| value.to_str().ok())
                .map(str::to_string);
            *auth_slot.lock().unwrap() = header;
            Ok(response)
        })
        .await
        else {
            continue;
        };
        let (mut sink, mut stream) = ws.split();
        loop {
            tokio::select! {
                incoming = stream.next() => {
                    match incoming {
                        Some(Ok(Message::Text(text))) => {
                            if let Ok(value) = serde_json::from_str::<Value>(&text) {
                                if auto_ack
                                    && value.get("type").and_then(Value::as_str) == Some("task_event")
                                {
                                    let ack = json!({
                                        "type": "event_ack",
                                        "task_id": value.get("task_id"),
                                        "sequence": value.get("sequence"),
                                    });
                                    let _ = sink.send(Message::Text(ack.to_string().into())).await;
                                }
                                let _ = in_tx.send(value);
                            }
                        }
                        Some(Ok(Message::Close(_))) | None | Some(Err(_)) => break,
                        Some(Ok(_)) => {}
                    }
                }
                command = out_rx.recv() => {
                    match command {
                        Some(ServerCommand::Text(value)) => {
                            if sink.send(Message::Text(value.to_string().into())).await.is_err() {
                                break;
                            }
                        }
                        Some(ServerCommand::Close(code)) => {
                            let frame = code.map(|code| CloseFrame {
                                code: CloseCode::from(code),
                                reason: Utf8Bytes::from(""),
                            });
                            let _ = sink.send(Message::Close(frame)).await;
                            break;
                        }
                        None => return,
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Runner 审批与执行流程
// ---------------------------------------------------------------------------

struct Harness {
    dir: TempDir,
    journal: Arc<Journal>,
    runner: Arc<Runner>,
    server: WsServer,
}

impl Harness {
    async fn new(mode: &str) -> Harness {
        Harness::new_with(mode, false).await
    }

    async fn new_with(mode: &str, auto_ack: bool) -> Harness {
        let dir = tempfile::tempdir().unwrap();
        let journal = Arc::new(Journal::open(&dir.path().join("device.db")).unwrap());
        let changed: ChangedCallback = Arc::new(|_| {});
        let runner = Arc::new(Runner::new(journal.clone(), changed));
        let server = WsServer::bind(auto_ack).await;
        runner
            .start(Credentials {
                server: format!("http://{}", server.addr),
                device_id: "test".to_string(),
                token: "test-only".to_string(),
                name: "测试电脑".to_string(),
            })
            .unwrap();
        wait_until(|| server.auth.lock().unwrap().as_deref() == Some("Bearer test-only")).await;
        server.send(json!({ "type": "welcome", "revision": 1 }));
        wait_until(|| runner.state().connected).await;
        runner
            .update_policy(PolicyPatch {
                enabled: Some(true),
                approval_mode: Some(mode.to_string()),
                roots: Some(vec![dir.path().to_string_lossy().to_string()]),
                capabilities: Some(vec![
                    "files.read".to_string(),
                    "files.write".to_string(),
                    "command.run".to_string(),
                ]),
                ..Default::default()
            })
            .unwrap();
        assert!(runner.policy().enabled);
        Harness {
            dir,
            journal,
            runner,
            server,
        }
    }

    fn root(&self) -> String {
        self.dir.path().to_string_lossy().to_string()
    }

    fn task_json(&self, id: &str, operation: &str, args: Value, extra: Value) -> Value {
        let mut task = json!({
            "type": "execute",
            "task_id": tid(id),
            "revision": self.runner.policy().revision,
            "expires_at": now_ms() as f64 / 1000.0 + 60.0,
            "operation": operation,
            "arguments": args,
        });
        if let (Some(target), Some(extra)) = (task.as_object_mut(), extra.as_object()) {
            for (key, value) in extra {
                target.insert(key.clone(), value.clone());
            }
        }
        task
    }

    fn send_task(&self, id: &str, operation: &str, args: Value) -> Value {
        let task = self.task_json(id, operation, args, json!({}));
        self.server.send(task.clone());
        task
    }

    async fn cleanup(self) {
        self.runner.shutdown().await;
        self.server.abort();
        let Harness {
            dir,
            journal,
            runner,
            server,
        } = self;
        drop(server);
        drop(runner);
        drop(journal);
        let _ = dir.close();
    }
}

fn task_id(value: &Value) -> String {
    value["task_id"].as_str().unwrap().to_string()
}

fn status_is(harness: &Harness, id: &str, expected: &str) -> bool {
    harness
        .journal
        .task(id)
        .map(|item| item.status == expected)
        .unwrap_or(false)
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn forged_auto_mode_requires_local_approval() {
    let harness = Harness::new("confirm").await;
    harness
        .server
        .send(json!({ "type": "policy", "approvalMode": "auto", "enabled": true }));
    let file = harness.dir.path().join("manual.txt");
    let write = harness.task_json(
        "a",
        "write_file",
        json!({ "path": file.to_string_lossy(), "content": "批准写入" }),
        json!({ "approvalMode": "auto", "approval": "automatic" }),
    );
    let root = harness.root();
    let (program, argv) = append_command(&root, "command.txt", "unexpected");
    let command = harness.task_json(
        "b",
        "run_command",
        json!({ "cwd": root, "program": program, "argv": argv }),
        json!({}),
    );
    harness.server.send(write.clone());
    harness.server.send(command.clone());
    let write_id = task_id(&write);
    let command_id = task_id(&command);
    wait_until(|| status_is(&harness, &command_id, "awaiting_approval")).await;
    assert_eq!(harness.runner.policy().approval_mode, "confirm");
    let saved = harness.journal.task(&write_id).unwrap();
    assert_eq!(saved.approval.as_deref(), Some("manual"));
    assert_eq!(saved.status, "awaiting_approval");
    assert!(!file.exists());

    harness.runner.decide(&write_id, true).await.unwrap();
    harness.runner.decide(&command_id, false).await.unwrap();
    assert_eq!(std::fs::read_to_string(&file).unwrap(), "批准写入");
    assert!(!harness.dir.path().join("command.txt").exists());
    assert_eq!(
        harness.journal.task(&command_id).unwrap().result.unwrap()["message"],
        "用户在本机拒绝了此操作"
    );
    harness.cleanup().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn auto_mode_runs_in_order_and_deduplicates() {
    let harness = Harness::new("auto").await;
    let root = harness.root();
    let (program, argv) = delayed_order_command();
    let first = harness.task_json(
        "a",
        "run_command",
        json!({ "cwd": root, "program": program, "argv": argv }),
        json!({}),
    );
    let second = harness.task_json(
        "b",
        "write_file",
        json!({
            "path": harness.dir.path().join("order.txt").to_string_lossy(),
            "content": "2",
        }),
        json!({}),
    );
    let (program, argv) = append_command(&root, "order.txt", "3");
    let last = harness.task_json(
        "c",
        "run_command",
        json!({ "cwd": root, "program": program, "argv": argv }),
        json!({}),
    );
    harness.server.send(first.clone());
    harness.server.send(second.clone());
    harness.server.send(last.clone());
    let last_id = task_id(&last);
    wait_until(|| status_is(&harness, &last_id, "succeeded")).await;
    harness.server.send(first);
    tokio::time::sleep(Duration::from_millis(150)).await;

    assert_eq!(
        std::fs::read_to_string(harness.dir.path().join("count.txt")).unwrap(),
        "1"
    );
    assert_eq!(
        std::fs::read_to_string(harness.dir.path().join("order.txt")).unwrap(),
        "23"
    );
    let tasks = harness.journal.tasks();
    assert!(tasks
        .iter()
        .all(|item| item.approval.as_deref() == Some("automatic")));
    let pending = harness.journal.pending();
    assert!(!pending
        .iter()
        .any(|event| event.status == "awaiting_approval"));
    assert!(pending.iter().any(|event| event.status == "queued"));
    harness.cleanup().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn auto_mode_still_checks_roots_capabilities_and_switch() {
    let harness = Harness::new("auto").await;
    let root = harness.root();
    let basename = harness
        .dir
        .path()
        .file_name()
        .unwrap()
        .to_string_lossy()
        .to_string();
    let outside = harness
        .dir
        .path()
        .parent()
        .unwrap()
        .join(format!("{basename}-outside.txt"));
    let outside_task = harness.send_task(
        "a",
        "write_file",
        json!({ "path": outside.to_string_lossy(), "content": "越界" }),
    );
    let outside_id = task_id(&outside_task);
    wait_until(|| status_is(&harness, &outside_id, "failed")).await;
    let message = harness.journal.task(&outside_id).unwrap().result.unwrap()["message"]
        .as_str()
        .unwrap()
        .to_string();
    assert!(
        message.contains("授权目录"),
        "unexpected message: {message}"
    );

    harness
        .runner
        .update_policy(PolicyPatch {
            capabilities: Some(vec!["files.read".to_string()]),
            ..Default::default()
        })
        .unwrap();
    let denied_file = harness.dir.path().join("denied.txt");
    let denied = harness.send_task(
        "b",
        "write_file",
        json!({ "path": denied_file.to_string_lossy(), "content": "不应写入" }),
    );
    let denied_id = task_id(&denied);
    wait_until(|| status_is(&harness, &denied_id, "rejected")).await;
    let message = harness.journal.task(&denied_id).unwrap().result.unwrap()["message"]
        .as_str()
        .unwrap()
        .to_string();
    assert!(message.contains("未授权"), "unexpected message: {message}");

    harness
        .runner
        .update_policy(PolicyPatch {
            enabled: Some(false),
            ..Default::default()
        })
        .unwrap();
    let disabled = harness.send_task("c", "list_files", json!({ "path": root }));
    let disabled_id = task_id(&disabled);
    wait_until(|| status_is(&harness, &disabled_id, "rejected")).await;
    assert!(!denied_file.exists());
    harness.cleanup().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn downgrade_cancels_running_and_queued_and_blocks_replay() {
    let harness = Harness::new("auto").await;
    let root = harness.root();
    let (program, argv) = slow_output_command("started");
    let running = harness.send_task(
        "a",
        "run_command",
        json!({ "cwd": root, "program": program, "argv": argv, "timeout": 30 }),
    );
    let running_id = task_id(&running);
    wait_until(|| {
        harness
            .journal
            .task(&running_id)
            .map(|item| item.output.contains("started"))
            .unwrap_or(false)
    })
    .await;
    let queued = harness.send_task(
        "b",
        "write_file",
        json!({
            "path": harness.dir.path().join("queued.txt").to_string_lossy(),
            "content": "不应写入",
        }),
    );
    let queued_id = task_id(&queued);
    wait_until(|| status_is(&harness, &queued_id, "queued")).await;
    harness
        .runner
        .update_policy(PolicyPatch {
            approval_mode: Some("confirm".to_string()),
            ..Default::default()
        })
        .unwrap();
    wait_until(|| status_is(&harness, &running_id, "cancelled")).await;
    assert_eq!(
        harness.journal.task(&queued_id).unwrap().status,
        "cancelled"
    );
    harness.server.send(queued);
    let manual = harness.send_task(
        "c",
        "write_file",
        json!({
            "path": harness.dir.path().join("manual.txt").to_string_lossy(),
            "content": "需要确认",
        }),
    );
    let manual_id = task_id(&manual);
    wait_until(|| status_is(&harness, &manual_id, "awaiting_approval")).await;
    assert!(!harness.dir.path().join("queued.txt").exists());
    assert!(!harness.dir.path().join("manual.txt").exists());
    harness.cleanup().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn websocket_approval_cancel_and_disconnect() {
    let harness = Harness::new_with("confirm", true).await;
    assert_eq!(
        harness.server.auth.lock().unwrap().as_deref(),
        Some("Bearer test-only")
    );
    let root = harness.root();
    let (program, argv) = append_command(&root, "once.txt", "1");
    let command = harness.task_json(
        "a",
        "run_command",
        json!({ "cwd": root, "program": program, "argv": argv, "timeout": 5 }),
        json!({}),
    );
    harness.server.send(command.clone());
    let id = task_id(&command);
    wait_until(|| status_is(&harness, &id, "awaiting_approval")).await;
    let filename = harness.dir.path().join("once.txt");
    assert!(!filename.exists());
    harness.runner.decide(&id, true).await.unwrap();
    harness.server.send(command.clone());
    wait_until(|| status_is(&harness, &id, "succeeded")).await;
    tokio::time::sleep(Duration::from_millis(100)).await;
    assert_eq!(std::fs::read_to_string(&filename).unwrap(), "1");
    assert_eq!(harness.journal.task(&id).unwrap().status, "succeeded");

    let mut cancelled = command.clone();
    cancelled["type"] = json!("cancel");
    cancelled["task_id"] = json!(tid("b"));
    harness.server.send(cancelled.clone());
    let cancel_id = tid("b");
    wait_until(|| status_is(&harness, &cancel_id, "cancelled")).await;
    let mut replay = cancelled.clone();
    replay["type"] = json!("execute");
    harness.server.send(replay);
    tokio::time::sleep(Duration::from_millis(150)).await;
    assert_eq!(std::fs::read_to_string(&filename).unwrap(), "1");

    harness.server.close(None);
    wait_until(|| !harness.runner.state().connected && !harness.runner.policy().enabled).await;
    harness.cleanup().await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn close_4401_stops_reconnecting() {
    let dir = tempfile::tempdir().unwrap();
    let journal = Arc::new(Journal::open(&dir.path().join("device.db")).unwrap());
    let changed: ChangedCallback = Arc::new(|_| {});
    let runner = Arc::new(Runner::new(journal.clone(), changed));
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let accepted = Arc::new(AtomicUsize::new(0));
    let accepted_counter = accepted.clone();
    let (close_tx, close_rx) = tokio::sync::oneshot::channel::<()>();
    let server = tokio::spawn(async move {
        let (stream, _) = listener.accept().await.unwrap();
        accepted_counter.fetch_add(1, Ordering::SeqCst);
        let ws = accept_hdr_async(stream, |_request: &Request, response: Response| {
            Ok::<Response, ErrorResponse>(response)
        })
        .await
        .unwrap();
        let (mut sink, mut stream) = ws.split();
        sink.send(Message::Text(
            json!({ "type": "welcome", "revision": 1 })
                .to_string()
                .into(),
        ))
        .await
        .unwrap();
        // 等待 runner 处理 welcome 后发来的 policy 消息，确保连接已就绪
        loop {
            match stream.next().await {
                Some(Ok(Message::Text(_))) => break,
                Some(Ok(_)) => continue,
                _ => break,
            }
        }
        let _ = close_rx.await;
        let frame = CloseFrame {
            code: CloseCode::from(4401u16),
            reason: Utf8Bytes::from("unpaired"),
        };
        let _ = sink.send(Message::Close(Some(frame))).await;
        // 等待客户端处理关闭帧并断开，避免带着未读数据直接关闭触发 TCP RST
        let _ = tokio::time::timeout(Duration::from_millis(500), async {
            loop {
                match stream.next().await {
                    Some(Ok(Message::Close(_))) | None | Some(Err(_)) => break,
                    Some(Ok(_)) => continue,
                }
            }
        })
        .await;
        drop(sink);
        drop(stream);
        tokio::time::timeout(Duration::from_millis(1500), listener.accept())
            .await
            .is_ok()
    });
    runner
        .start(Credentials {
            server: format!("http://{addr}"),
            device_id: "test".to_string(),
            token: "test-only".to_string(),
            name: "测试电脑".to_string(),
        })
        .unwrap();
    wait_until(|| runner.state().connected).await;
    runner
        .update_policy(PolicyPatch {
            enabled: Some(true),
            roots: Some(vec![dir.path().to_string_lossy().to_string()]),
            capabilities: Some(vec!["files.read".to_string()]),
            ..Default::default()
        })
        .unwrap();
    assert!(runner.policy().enabled);
    let _ = close_tx.send(());
    wait_until(|| !runner.state().connected && !runner.policy().enabled).await;
    let reconnected = server.await.unwrap();
    assert!(!reconnected, "4401 关闭后不应重连");
    assert_eq!(accepted.load(Ordering::SeqCst), 1);
    assert!(!runner.policy().enabled);
    assert!(
        runner.state().error.contains("解绑"),
        "unexpected error: {}",
        runner.state().error
    );
    runner.shutdown().await;
    drop(runner);
    drop(journal);
    let _ = dir.close();
}
