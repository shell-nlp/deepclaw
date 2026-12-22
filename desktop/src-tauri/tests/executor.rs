use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::{json, Value};
use tokio_util::sync::CancellationToken;

use deepclaw_desktop_lib::executor::{execute, now_ms};
use deepclaw_desktop_lib::protocol::{ExecuteTask, Policy};

fn task(operation: &str, args: Value) -> ExecuteTask {
    ExecuteTask {
        kind: "execute".to_string(),
        task_id: "a".repeat(64),
        revision: 7,
        operation: operation.to_string(),
        arguments: args,
        expires_at: now_ms() as f64 / 1000.0 + 60.0,
    }
}

fn access(root: &Path) -> impl Fn() -> Policy + Send + Sync {
    let policy = Policy {
        enabled: true,
        revision: 7,
        capabilities: vec![
            "files.read".to_string(),
            "files.write".to_string(),
            "command.run".to_string(),
        ],
        roots: vec![root.to_string_lossy().to_string()],
        approval_mode: "confirm".to_string(),
    };
    move || policy.clone()
}

#[cfg(windows)]
fn output_exit_command() -> (String, Vec<String>) {
    (
        "node".to_string(),
        vec![
            "-e".to_string(),
            "process.stdout.write(\"你好\");process.exitCode=3".to_string(),
        ],
    )
}

#[cfg(not(windows))]
fn output_exit_command() -> (String, Vec<String>) {
    (
        "sh".to_string(),
        vec!["-c".to_string(), "printf '你好'; exit 3".to_string()],
    )
}

#[cfg(windows)]
fn slow_command() -> (String, Vec<String>) {
    (
        "node".to_string(),
        vec!["-e".to_string(), "setInterval(()=>{},100)".to_string()],
    )
}

#[cfg(not(windows))]
fn slow_command() -> (String, Vec<String>) {
    (
        "sh".to_string(),
        vec!["-c".to_string(), "sleep 30".to_string()],
    )
}

#[tokio::test]
async fn file_read_write_and_size_limit() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("text.txt");
    let access = access(dir.path());

    let written = execute(
        &task(
            "write_file",
            json!({ "path": file.to_string_lossy(), "content": "本机测试" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("写入应成功");
    assert_eq!(written["message"], "文件已写入");

    let read = execute(
        &task("read_file", json!({ "path": file.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("读取应成功");
    assert_eq!(read["content"], "本机测试");

    let listed = execute(
        &task("list_files", json!({ "path": dir.path().to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("列目录应成功");
    let entries = listed["entries"].as_array().unwrap();
    assert!(entries
        .iter()
        .any(|entry| entry["name"] == "text.txt" && entry["directory"] == false));

    let big = "x".repeat(262145);
    let error = execute(
        &task(
            "write_file",
            json!({ "path": file.to_string_lossy(), "content": big }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("256 KB"), "unexpected error: {error}");

    let big_file = dir.path().join("big.txt");
    std::fs::write(&big_file, "x".repeat(262145)).unwrap();
    let error = execute(
        &task("read_file", json!({ "path": big_file.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("256 KB"), "unexpected error: {error}");
}

#[tokio::test]
async fn path_escape_and_missing_files_rejected() {
    let dir = tempfile::tempdir().unwrap();
    let allowed = dir.path().join("allowed");
    std::fs::create_dir(&allowed).unwrap();
    let outside = dir.path().join("allowed-extra");
    std::fs::create_dir(&outside).unwrap();
    let secret = outside.join("secret.txt");
    std::fs::write(&secret, "secret").unwrap();
    let access = access(&allowed);

    let error = execute(
        &task("read_file", json!({ "path": secret.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let error = execute(
        &task(
            "write_file",
            json!({ "path": outside.join("new.txt").to_string_lossy(), "content": "x" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let missing = allowed.join("missing.txt");
    let error = execute(
        &task("read_file", json!({ "path": missing.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("不存在"), "unexpected error: {error}");

    let sneaky = allowed.join("..").join("escape.txt");
    let error = execute(
        &task(
            "write_file",
            json!({ "path": sneaky.to_string_lossy(), "content": "x" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");
    assert!(!dir.path().join("escape.txt").exists());

    let created = execute(
        &task(
            "write_file",
            json!({ "path": allowed.join("new.txt").to_string_lossy(), "content": "ok" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("允许目录内新文件应可写入");
    assert_eq!(created["message"], "文件已写入");

    let error = execute(
        &task(
            "run_command",
            json!({
                "cwd": outside.to_string_lossy(),
                "program": "echo",
                "argv": ["x"],
            }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");
}

#[tokio::test]
async fn command_output_exit_code_timeout_and_cancel() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().to_string_lossy().to_string();
    let access = access(dir.path());

    let (program, argv) = output_exit_command();
    let output = Arc::new(Mutex::new(String::new()));
    let sink = output.clone();
    let result = execute(
        &task(
            "run_command",
            json!({ "cwd": root, "program": program, "argv": argv, "timeout": 5 }),
        ),
        &access,
        CancellationToken::new(),
        move |text| sink.lock().unwrap().push_str(&text),
    )
    .await
    .expect("命令应执行成功");
    assert_eq!(result["exit_code"], 3);
    assert_eq!(output.lock().unwrap().as_str(), "你好");

    let (program, argv) = slow_command();
    let error = execute(
        &task(
            "run_command",
            json!({ "cwd": root, "program": program, "argv": argv, "timeout": 1 }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("超时") || error.contains("停止"), "unexpected error: {error}");

    let (program, argv) = slow_command();
    let token = CancellationToken::new();
    let canceller = token.clone();
    tokio::spawn(async move {
        tokio::time::sleep(Duration::from_millis(150)).await;
        canceller.cancel();
    });
    let error = execute(
        &task(
            "run_command",
            json!({ "cwd": root, "program": program, "argv": argv, "timeout": 30 }),
        ),
        &access,
        token,
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("停止") || error.contains("超时"), "unexpected error: {error}");
}
