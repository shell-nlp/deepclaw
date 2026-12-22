use std::process::Stdio;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde_json::{json, Value};
use tokio::io::AsyncReadExt;
use tokio::process::Command;
use tokio_util::sync::CancellationToken;

use crate::permissions::{assert_permission, authorized_path};
use crate::protocol::{ExecuteTask, Policy};

const MAX_READ_BYTES: usize = 262144;
const MAX_OUTPUT_BYTES: usize = 131072;

pub fn now_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|value| value.as_millis() as i64)
        .unwrap_or(0)
}

struct Utf8Decoder {
    pending: Vec<u8>,
}

impl Utf8Decoder {
    fn new() -> Self {
        Self { pending: Vec::new() }
    }

    fn push(&mut self, data: &[u8]) -> String {
        if data.is_empty() {
            return String::new();
        }
        self.pending.extend_from_slice(data);
        let mut output = String::new();
        loop {
            match std::str::from_utf8(&self.pending) {
                Ok(text) => {
                    output.push_str(text);
                    self.pending.clear();
                    break;
                }
                Err(error) => {
                    let valid = error.valid_up_to();
                    if valid > 0 {
                        if let Ok(text) = std::str::from_utf8(&self.pending[..valid]) {
                            output.push_str(text);
                        }
                    }
                    match error.error_len() {
                        Some(length) => {
                            output.push('\u{FFFD}');
                            self.pending.drain(..valid + length);
                            if self.pending.is_empty() {
                                break;
                            }
                        }
                        None => {
                            self.pending.drain(..valid);
                            break;
                        }
                    }
                }
            }
        }
        output
    }

    fn finish(&mut self) -> String {
        if self.pending.is_empty() {
            return String::new();
        }
        let output = String::from_utf8_lossy(&self.pending).into_owned();
        self.pending.clear();
        output
    }
}

/// 执行本机操作，路径解析后再次校验权限。
pub async fn execute<F, O>(
    task: &ExecuteTask,
    policy: F,
    cancel: CancellationToken,
    output: O,
) -> Result<Value, String>
where
    F: Fn() -> Policy + Send + Sync,
    O: Fn(String) + Send + Sync + 'static,
{
    assert_permission(task, &policy(), now_ms())?;
    let args = &task.arguments;
    let input = if task.operation == "run_command" {
        args.get("cwd").and_then(Value::as_str).unwrap_or("")
    } else {
        args.get("path").and_then(Value::as_str).unwrap_or("")
    };
    let filename = authorized_path(input, &policy().roots, task.operation == "write_file").await?;
    assert_permission(task, &policy(), now_ms())?;
    if cancel.is_cancelled() {
        return Err("操作已取消".to_string());
    }

    match task.operation.as_str() {
        "list_files" => {
            let mut directory = tokio::fs::read_dir(&filename)
                .await
                .map_err(|error| error.to_string())?;
            let mut entries = Vec::new();
            let mut total = 0usize;
            while let Some(entry) = directory.next_entry().await.map_err(|error| error.to_string())? {
                total += 1;
                if entries.len() >= 1000 {
                    continue;
                }
                let file_type = entry.file_type().await.map_err(|error| error.to_string())?;
                entries.push(json!({
                    "name": entry.file_name().to_string_lossy(),
                    "directory": file_type.is_dir(),
                    "link": file_type.is_symlink(),
                }));
            }
            Ok(json!({ "entries": entries, "truncated": total > 1000 }))
        }
        "read_file" => {
            let mut file = tokio::fs::File::open(&filename)
                .await
                .map_err(|error| error.to_string())?;
            let metadata = file.metadata().await.map_err(|error| error.to_string())?;
            if !metadata.is_file() || metadata.len() > MAX_READ_BYTES as u64 {
                return Err("仅支持读取不超过 256 KB 的文本文件".to_string());
            }
            let mut bytes = Vec::new();
            file.read_to_end(&mut bytes).await.map_err(|error| error.to_string())?;
            Ok(json!({ "content": String::from_utf8_lossy(&bytes) }))
        }
        "write_file" => {
            let content = args
                .get("content")
                .and_then(Value::as_str)
                .ok_or_else(|| "写入内容不能超过 256 KB".to_string())?;
            if content.len() > MAX_READ_BYTES {
                return Err("写入内容不能超过 256 KB".to_string());
            }
            if cancel.is_cancelled() {
                return Err("操作已取消".to_string());
            }
            tokio::fs::write(&filename, content.as_bytes())
                .await
                .map_err(|error| error.to_string())?;
            Ok(json!({ "message": "文件已写入" }))
        }
        "run_command" => {
            let program = args
                .get("program")
                .and_then(Value::as_str)
                .filter(|value| !value.is_empty())
                .ok_or_else(|| "命令参数不合法".to_string())?;
            let argv_values = args
                .get("argv")
                .and_then(Value::as_array)
                .ok_or_else(|| "命令参数不合法".to_string())?;
            if argv_values.len() > 128 {
                return Err("命令参数不合法".to_string());
            }
            let mut argv = Vec::with_capacity(argv_values.len());
            for value in argv_values {
                argv.push(
                    value
                        .as_str()
                        .ok_or_else(|| "命令参数不合法".to_string())?
                        .to_string(),
                );
            }
            let timeout = args
                .get("timeout")
                .and_then(|value| value.as_f64().or_else(|| value.as_str().and_then(|text| text.parse().ok())))
                .filter(|value| *value != 0.0 && value.is_finite())
                .unwrap_or(60.0)
                .clamp(1.0, 300.0);
            run_command(program, &argv, &filename, timeout, cancel, Arc::new(output)).await
        }
        _ => Err("本机未授权此操作".to_string()),
    }
}

async fn read_stream<R>(
    mut stream: R,
    counter: Arc<AtomicUsize>,
    output: Arc<dyn Fn(String) + Send + Sync>,
) where
    R: tokio::io::AsyncRead + Unpin + Send + 'static,
{
    let mut decoder = Utf8Decoder::new();
    let mut buffer = [0u8; 8192];
    loop {
        match stream.read(&mut buffer).await {
            Ok(0) | Err(_) => break,
            Ok(length) => {
                let consumed = counter.load(Ordering::SeqCst);
                if consumed >= MAX_OUTPUT_BYTES {
                    continue;
                }
                let remaining = MAX_OUTPUT_BYTES - consumed;
                let take = remaining.min(length);
                counter.fetch_add(take, Ordering::SeqCst);
                let text = decoder.push(&buffer[..take]);
                if !text.is_empty() {
                    output(text);
                }
            }
        }
    }
    let tail = decoder.finish();
    if !tail.is_empty() {
        output(tail);
    }
}

async fn kill_tree(pid: Option<u32>) {
    let Some(pid) = pid else {
        return;
    };
    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        let mut command = Command::new("taskkill.exe");
        command
            .args(["/pid", &pid.to_string(), "/T", "/F"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW);
        let _ = command.status().await;
    }
    #[cfg(not(windows))]
    {
        let mut command = Command::new("kill");
        command.args(["-KILL", &format!("-{}", pid)]);
        if command.status().await.is_err() {
            let _ = Command::new("kill")
                .args(["-KILL", &pid.to_string()])
                .status()
                .await;
        }
    }
}

async fn run_command(
    program: &str,
    argv: &[String],
    cwd: &str,
    timeout: f64,
    cancel: CancellationToken,
    output: Arc<dyn Fn(String) + Send + Sync>,
) -> Result<Value, String> {
    let mut command = Command::new(program);
    command
        .args(argv)
        .current_dir(cwd)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(unix)]
    {
        command.process_group(0);
    }
    let mut child = command
        .spawn()
        .map_err(|_| "程序启动失败，请检查程序是否安装".to_string())?;
    let pid = child.id();
    let counter = Arc::new(AtomicUsize::new(0));
    let mut readers = Vec::new();
    if let Some(stdout) = child.stdout.take() {
        readers.push(tokio::spawn(read_stream(stdout, counter.clone(), output.clone())));
    }
    if let Some(stderr) = child.stderr.take() {
        readers.push(tokio::spawn(read_stream(stderr, counter.clone(), output.clone())));
    }

    let wait_result = {
        let wait = child.wait();
        tokio::pin!(wait);
        tokio::select! {
            result = &mut wait => match result {
                Ok(status) => Ok(status),
                Err(_) => Err("进程已停止或已超时".to_string()),
            },
            _ = tokio::time::sleep(Duration::from_secs_f64(timeout)) => {
                kill_tree(pid).await;
                let _ = (&mut wait).await;
                Err("进程已停止或已超时".to_string())
            },
            _ = cancel.cancelled() => {
                kill_tree(pid).await;
                let _ = (&mut wait).await;
                Err("进程已停止或已超时".to_string())
            },
        }
    };
    for reader in readers {
        let _ = reader.await;
    }
    match wait_result {
        Ok(status) => Ok(json!({
            "exit_code": status.code(),
            "output_truncated": counter.load(Ordering::SeqCst) >= MAX_OUTPUT_BYTES,
        })),
        Err(error) => Err(error),
    }
}
