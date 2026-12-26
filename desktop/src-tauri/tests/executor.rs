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
fn shell_output_exit_command() -> String {
    "[Console]::Out.Write('hello'); exit 3".to_string()
}

#[cfg(not(windows))]
fn shell_output_exit_command() -> String {
    "printf 'hello'; exit 3".to_string()
}

#[cfg(windows)]
fn shell_slow_command() -> String {
    "Start-Sleep -Seconds 30".to_string()
}

#[cfg(not(windows))]
fn shell_slow_command() -> String {
    "sleep 30".to_string()
}

#[tokio::test]
async fn read_write_edit_and_ls_work_inside_authorized_root() {
    let dir = tempfile::tempdir().unwrap();
    let nested = dir.path().join("new").join("nested").join("code.txt");
    let access = access(dir.path());

    let written = execute(
        &task(
            "write",
            json!({ "path": nested.to_string_lossy(), "content": "alpha\nbeta\ngamma\n" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("写入应成功");
    assert_eq!(written["message"], "文件已写入");

    let read = execute(
        &task(
            "read",
            json!({ "path": nested.to_string_lossy(), "offset": 2, "limit": 1 }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("读取应成功");
    assert!(read["content"].as_str().unwrap().starts_with("beta"));
    assert_eq!(read["total_lines"], 3);

    let edited = execute(
        &task(
            "edit",
            json!({
                "path": nested.to_string_lossy(),
                "edits": [
                    { "old_text": "alpha", "new_text": "ALPHA" },
                    { "old_text": "gamma", "new_text": "GAMMA" }
                ]
            }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("精确编辑应成功");
    assert_eq!(edited["edits_applied"], 2);
    assert_eq!(
        std::fs::read_to_string(&nested).unwrap(),
        "ALPHA\nbeta\nGAMMA\n"
    );

    let listed = execute(
        &task(
            "ls",
            json!({ "path": dir.path().to_string_lossy(), "limit": 10 }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("列目录应成功");
    assert!(listed["entries"]
        .as_array()
        .unwrap()
        .iter()
        .any(|entry| entry["name"] == "new"));
}

#[tokio::test]
async fn edit_rejects_duplicate_and_overlapping_matches() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("sample.txt");
    std::fs::write(&file, "abc abc\ndef\n").unwrap();
    let access = access(dir.path());

    let duplicate = execute(
        &task("edit", json!({ "path": file.to_string_lossy(), "edits": [{ "old_text": "abc", "new_text": "x" }] })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(duplicate.contains("唯一"));

    std::fs::write(&file, "abcdef\n").unwrap();
    let overlap = execute(
        &task(
            "edit",
            json!({ "path": file.to_string_lossy(), "edits": [
            { "old_text": "abc", "new_text": "x" },
            { "old_text": "cde", "new_text": "y" }
        ] }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(overlap.contains("重叠"));
}

#[tokio::test]
async fn grep_and_find_return_relative_results_and_respect_gitignore() {
    let dir = tempfile::tempdir().unwrap();
    let src = dir.path().join("src");
    std::fs::create_dir_all(src.join("nested")).unwrap();
    std::fs::write(src.join("main.ts"), "const needle = 1;\n").unwrap();
    std::fs::write(src.join("nested").join("other.ts"), "const Needle = 2;\n").unwrap();
    std::fs::write(dir.path().join("ignored.txt"), "needle ignored\n").unwrap();
    std::fs::write(dir.path().join(".gitignore"), "ignored.txt\n").unwrap();
    let access = access(dir.path());

    let grep = execute(
        &task(
            "grep",
            json!({
                "path": dir.path().to_string_lossy(),
                "pattern": "needle",
                "ignore_case": true,
                "glob": "**/*.ts",
                "limit": 10
            }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("内容搜索应成功");
    assert_eq!(grep["matches"], 2);
    let content = grep["content"].as_str().unwrap();
    assert!(content.contains("src/main.ts:1"));
    assert!(content.contains("src/nested/other.ts:1"));
    assert!(!content.contains("ignored.txt"));

    let find = execute(
        &task(
            "find",
            json!({ "path": dir.path().to_string_lossy(), "pattern": "**/*.ts", "limit": 10 }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("文件查找应成功");
    let paths = find["paths"].as_array().unwrap();
    assert_eq!(paths.len(), 2);
    assert!(paths.iter().any(|path| path == "src/main.ts"));
    assert!(paths.iter().any(|path| path == "src/nested/other.ts"));
}

#[tokio::test]
async fn write_and_read_enforce_size_limits() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("text.txt");
    let access = access(dir.path());

    let big_write = "x".repeat(1024 * 1024 + 1);
    let error = execute(
        &task(
            "write",
            json!({ "path": file.to_string_lossy(), "content": big_write }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("1 MB"));

    let big_file = dir.path().join("big.txt");
    std::fs::write(&big_file, vec![b'x'; 8 * 1024 * 1024 + 1]).unwrap();
    let error = execute(
        &task("read", json!({ "path": big_file.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("8 MB"));
}

#[tokio::test]
async fn read_detects_supported_images_and_rejects_oversized_images() {
    let dir = tempfile::tempdir().unwrap();
    let image = dir.path().join("sample.png");
    std::fs::write(&image, b"\x89PNG\r\n\x1a\nsmall").unwrap();
    let access = access(dir.path());

    let result = execute(
        &task("read", json!({ "path": image.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("PNG 图片应可读取");
    assert_eq!(result["kind"], "image");
    assert_eq!(result["mime_type"], "image/png");
    assert!(result["data"].as_str().unwrap().len() > 8);

    let oversized = dir.path().join("large.png");
    let mut bytes = b"\x89PNG\r\n\x1a\n".to_vec();
    bytes.extend(vec![b'x'; 1024 * 1024]);
    std::fs::write(&oversized, bytes).unwrap();
    let error = execute(
        &task("read", json!({ "path": oversized.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("1 MB"));
}

#[tokio::test]
async fn path_escape_and_missing_parents_are_checked() {
    let dir = tempfile::tempdir().unwrap();
    let allowed = dir.path().join("allowed");
    std::fs::create_dir(&allowed).unwrap();
    let outside = dir.path().join("allowed-extra");
    std::fs::create_dir(&outside).unwrap();
    let secret = outside.join("secret.txt");
    std::fs::write(&secret, "secret").unwrap();
    let access = access(&allowed);

    let error = execute(
        &task("read", json!({ "path": secret.to_string_lossy() })),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let error = execute(
        &task(
            "write",
            json!({ "path": outside.join("new.txt").to_string_lossy(), "content": "x" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(error.contains("授权目录"), "unexpected error: {error}");

    let nested = allowed.join("one").join("two").join("new.txt");
    let created = execute(
        &task(
            "write",
            json!({ "path": nested.to_string_lossy(), "content": "ok" }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .expect("授权目录内嵌套新文件应可写入");
    assert_eq!(created["message"], "文件已写入");
    assert!(nested.exists());
}

#[tokio::test]
async fn merged_shell_returns_output_exit_code_timeout_and_cancel() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().to_string_lossy().to_string();
    let access = access(dir.path());

    let output = Arc::new(Mutex::new(String::new()));
    let sink = output.clone();
    let result = execute(
        &task("shell", json!({ "cwd": root, "command": shell_output_exit_command(), "shell": "auto", "timeout": 5 })),
        &access,
        CancellationToken::new(),
        move |text| sink.lock().unwrap().push_str(&text),
    )
    .await
    .expect("Shell 命令应执行成功");
    assert_eq!(result["exit_code"], 3);
    assert!(matches!(
        result["shell"].as_str(),
        Some("bash" | "powershell")
    ));
    assert_eq!(output.lock().unwrap().as_str(), "hello");

    let error = execute(
        &task(
            "shell",
            json!({ "cwd": root, "command": shell_slow_command(), "shell": "auto", "timeout": 1 }),
        ),
        &access,
        CancellationToken::new(),
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(
        error.contains("超时") || error.contains("停止"),
        "unexpected error: {error}"
    );

    let token = CancellationToken::new();
    let canceller = token.clone();
    tokio::spawn(async move {
        tokio::time::sleep(Duration::from_millis(150)).await;
        canceller.cancel();
    });
    let error = execute(
        &task(
            "shell",
            json!({ "cwd": root, "command": shell_slow_command(), "shell": "auto", "timeout": 30 }),
        ),
        &access,
        token,
        |_| {},
    )
    .await
    .unwrap_err();
    assert!(
        error.contains("超时") || error.contains("停止"),
        "unexpected error: {error}"
    );
}
