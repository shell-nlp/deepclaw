use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use base64::Engine;
use globset::{GlobBuilder, GlobMatcher};
use ignore::WalkBuilder;
use regex::RegexBuilder;
use serde_json::{json, Value};
use tokio::io::AsyncReadExt;
use tokio::process::{Child, Command};
use tokio_util::sync::CancellationToken;

use crate::permissions::{assert_permission, authorized_path};
use crate::protocol::{ExecuteTask, Policy};

const MAX_READ_FILE_BYTES: u64 = 8 * 1024 * 1024;
const MAX_IMAGE_BYTES: usize = 1024 * 1024;
const MAX_WRITE_BYTES: usize = 1024 * 1024;
const MAX_TOOL_TEXT_BYTES: usize = 50 * 1024;
const MAX_OUTPUT_BYTES: usize = 50 * 1024;
const DEFAULT_READ_LINES: usize = 2000;
const DEFAULT_LS_LIMIT: usize = 500;
const DEFAULT_GREP_LIMIT: usize = 100;
const DEFAULT_FIND_LIMIT: usize = 1000;
const GREP_MAX_LINE_CHARS: usize = 2000;
const POWERSHELL_UTF8_PREFIX: &str =
    "try { [Console]::OutputEncoding=[System.Text.Encoding]::UTF8 } catch {}\n";
const POWERSHELL_EXIT_SUFFIX: &str = "\n;\nif ($?) { exit 0 }\nif (($LASTEXITCODE -eq 0) -and (\"$($Error[0].FullyQualifiedErrorId)\" -like \"NativeCommandError*\")) { exit 0 }\nexit 1";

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
        Self {
            pending: Vec::new(),
        }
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

/// 从工具参数读取必填字符串。
///
/// Args:
///     args: 工具调用参数。
///     name: 参数名。
fn required_string<'a>(args: &'a Value, name: &str) -> Result<&'a str, String> {
    args.get(name)
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .ok_or_else(|| format!("缺少有效参数：{name}"))
}

/// 从工具参数读取整数并限制范围。
///
/// Args:
///     args: 工具调用参数。
///     name: 参数名。
///     default: 参数缺省值。
///     minimum: 允许的最小值。
///     maximum: 允许的最大值。
fn integer_argument(
    args: &Value,
    name: &str,
    default: usize,
    minimum: usize,
    maximum: usize,
) -> Result<usize, String> {
    let value = args
        .get(name)
        .and_then(Value::as_u64)
        .map(|item| item as usize)
        .unwrap_or(default);
    if value < minimum || value > maximum {
        return Err(format!("参数 {name} 必须在 {minimum} 到 {maximum} 之间"));
    }
    Ok(value)
}

/// 将超长 UTF-8 文本截断到指定字节数。
///
/// Args:
///     text: 待截断文本。
///     limit: 最大字节数。
fn truncate_utf8(text: &str, limit: usize) -> (String, bool) {
    if text.len() <= limit {
        return (text.to_string(), false);
    }
    let mut end = limit;
    while end > 0 && !text.is_char_boundary(end) {
        end -= 1;
    }
    (text[..end].to_string(), true)
}

/// 合并多行文本并限制结果大小。
///
/// Args:
///     lines: 待合并行。
///     limit: 最大字节数。
fn join_limited(lines: &[String], limit: usize) -> (String, bool) {
    let mut output = String::new();
    for line in lines {
        let addition = if output.is_empty() {
            line.len()
        } else {
            line.len() + 1
        };
        if output.len() + addition > limit {
            if output.is_empty() {
                return truncate_utf8(line, limit);
            }
            return (output, true);
        }
        if !output.is_empty() {
            output.push('\n');
        }
        output.push_str(line);
    }
    (output, false)
}

/// 把路径转换成稳定的正斜杠展示格式。
///
/// Args:
///     path: 待展示路径。
fn display_path(path: &Path) -> String {
    path.to_string_lossy().replace('\\', "/")
}

/// 按文件头识别设备读取支持的内置图片类型。
///
/// Args:
///     data: 文件头部或其完整字节。
fn image_mime_type(data: &[u8]) -> Option<&'static str> {
    if data.starts_with(b"\x89PNG\r\n\x1a\n") {
        return Some("image/png");
    }
    if data.starts_with(b"\xff\xd8\xff") {
        return Some("image/jpeg");
    }
    if data.starts_with(b"GIF87a") || data.starts_with(b"GIF89a") {
        return Some("image/gif");
    }
    if data.len() >= 12 && data.starts_with(b"RIFF") && &data[8..12] == b"WEBP" {
        return Some("image/webp");
    }
    if data.starts_with(b"BM") {
        return Some("image/bmp");
    }
    None
}

/// 编译文件过滤 glob。
///
/// Args:
///     pattern: glob 文本。
fn compile_glob(pattern: &str) -> Result<GlobMatcher, String> {
    GlobBuilder::new(pattern)
        .literal_separator(true)
        .backslash_escape(true)
        .build()
        .map(|glob| glob.compile_matcher())
        .map_err(|error| format!("glob 模式不合法：{error}"))
}

/// 判断相对路径是否匹配 glob。
///
/// Args:
///     glob: 已编译 glob。
///     pattern: 原始 glob 文本。
///     relative: 相对搜索目录的路径。
fn matches_glob(glob: &GlobMatcher, pattern: &str, relative: &Path) -> bool {
    let has_separator = pattern.contains('/') || pattern.contains('\\');
    if has_separator {
        return glob.is_match(display_path(relative));
    }
    relative
        .file_name()
        .and_then(|value| value.to_str())
        .map(|value| glob.is_match(value))
        .unwrap_or(false)
}

/// 创建遵守 gitignore 的目录遍历器。
///
/// Args:
///     root: 搜索根目录。
fn walk_root(root: &Path) -> ignore::Walk {
    WalkBuilder::new(root)
        .hidden(false)
        .follow_links(false)
        .git_ignore(true)
        .git_global(true)
        .git_exclude(true)
        .require_git(false)
        .build()
}

/// 读取文本文件或受大小限制的图片文件。
///
/// Args:
///     path: 已授权的文件路径。
///     offset: 从 1 开始的行号。
///     limit: 最大读取行数。
async fn read_file(path: &str, offset: usize, limit: Option<usize>) -> Result<Value, String> {
    let bytes = tokio::fs::read(path)
        .await
        .map_err(|error| error.to_string())?;
    if let Some(mime_type) = image_mime_type(&bytes) {
        if bytes.len() > MAX_IMAGE_BYTES {
            return Err("图片不能超过 1 MB".to_string());
        }
        return Ok(json!({
            "kind": "image",
            "mime_type": mime_type,
            "data": base64::engine::general_purpose::STANDARD.encode(&bytes),
            "bytes": bytes.len(),
            "message": format!("已读取图片 {mime_type}"),
        }));
    }
    if bytes.len() as u64 > MAX_READ_FILE_BYTES {
        return Err("文件超过 8 MB，请使用 device_shell 分段读取".to_string());
    }
    if bytes.contains(&0) {
        return Err("device_read 仅支持文本文件和 PNG/JPEG/GIF/WebP/BMP 图片".to_string());
    }
    let text = String::from_utf8_lossy(&bytes);
    let lines: Vec<&str> = text.lines().collect();
    let total = lines.len();
    if total == 0 {
        return Ok(json!({ "content": "", "total_lines": 0, "truncated": false }));
    }
    let start = offset.saturating_sub(1);
    if start >= total {
        return Err(format!("offset {offset} 超出文件总行数 {total}"));
    }
    let requested = limit.unwrap_or(DEFAULT_READ_LINES).min(10000);
    let desired_end = (start + requested).min(total);
    let mut selected = Vec::<String>::new();
    let mut used = 0usize;
    let mut truncated = false;
    for line in lines.iter().take(desired_end).skip(start) {
        let addition = if selected.is_empty() {
            line.len()
        } else {
            line.len() + 1
        };
        if used + addition > MAX_TOOL_TEXT_BYTES {
            if selected.is_empty() {
                let (part, _) = truncate_utf8(line, MAX_TOOL_TEXT_BYTES);
                selected.push(part);
            }
            truncated = true;
            break;
        }
        used += addition;
        selected.push((*line).to_string());
    }
    let mut content = selected.join("\n");
    let next_offset = start + selected.len() + 1;
    if truncated || next_offset <= total {
        let end = start + selected.len();
        content.push_str(&format!(
            "\n\n[Showing lines {}-{} of {}. Use offset={} to continue.]",
            start + 1,
            end.max(start + 1),
            total,
            next_offset
        ));
    }
    Ok(json!({
        "content": content,
        "total_lines": total,
        "truncated": truncated || next_offset <= total,
        "next_offset": if next_offset <= total { Some(next_offset) } else { None },
    }))
}

/// 创建或覆盖文本文件。
///
/// Args:
///     path: 已授权文件路径。
///     content: 写入内容。
async fn write_text(path: &str, content: &str) -> Result<Value, String> {
    if content.len() > MAX_WRITE_BYTES {
        return Err("写入内容不能超过 1 MB".to_string());
    }
    if let Some(parent) = Path::new(path).parent() {
        tokio::fs::create_dir_all(parent)
            .await
            .map_err(|error| error.to_string())?;
    }
    tokio::fs::write(path, content.as_bytes())
        .await
        .map_err(|error| error.to_string())?;
    Ok(json!({ "message": "文件已写入", "bytes": content.len() }))
}

/// 对文本文件应用多个唯一且不重叠的精确替换。
///
/// Args:
///     path: 已授权文件路径。
///     edits: old_text/new_text 替换数组。
async fn edit_text(path: &str, edits: &[Value]) -> Result<Value, String> {
    if edits.is_empty() {
        return Err("edits 至少需要一项".to_string());
    }
    if edits.len() > 100 {
        return Err("edits 不能超过 100 项".to_string());
    }
    let bytes = tokio::fs::read(path)
        .await
        .map_err(|error| error.to_string())?;
    if bytes.len() as u64 > MAX_READ_FILE_BYTES {
        return Err("待编辑文件不能超过 8 MB".to_string());
    }
    let content =
        String::from_utf8(bytes).map_err(|_| "device_edit 仅支持 UTF-8 文本文件".to_string())?;
    let mut replacements = Vec::<(usize, usize, String)>::new();
    for edit in edits {
        let old_text = required_string(edit, "old_text")?;
        let new_text = edit
            .get("new_text")
            .and_then(Value::as_str)
            .ok_or_else(|| "new_text 必须是字符串".to_string())?;
        let matches: Vec<usize> = content
            .match_indices(old_text)
            .map(|(index, _)| index)
            .collect();
        if matches.len() != 1 {
            return Err(format!(
                "old_text 必须唯一匹配，实际匹配 {} 次：{}",
                matches.len(),
                old_text
            ));
        }
        replacements.push((
            matches[0],
            matches[0] + old_text.len(),
            new_text.to_string(),
        ));
    }
    replacements.sort_by_key(|item| item.0);
    for pair in replacements.windows(2) {
        if pair[1].0 < pair[0].1 {
            return Err("edits 中存在重叠区域".to_string());
        }
    }
    let mut updated = String::with_capacity(content.len());
    let mut cursor = 0usize;
    for (start, end, replacement) in &replacements {
        updated.push_str(&content[cursor..*start]);
        updated.push_str(replacement);
        cursor = *end;
    }
    updated.push_str(&content[cursor..]);
    if updated.len() > MAX_READ_FILE_BYTES as usize {
        return Err("编辑后的文件不能超过 8 MB".to_string());
    }
    tokio::fs::write(path, updated.as_bytes())
        .await
        .map_err(|error| error.to_string())?;
    Ok(json!({ "message": "文件已编辑", "edits_applied": replacements.len() }))
}

/// 列出目录内容并按名称排序。
///
/// Args:
///     path: 已授权目录路径。
///     limit: 最大条目数。
async fn list_directory(path: &str, limit: usize) -> Result<Value, String> {
    let mut directory = tokio::fs::read_dir(path)
        .await
        .map_err(|error| error.to_string())?;
    let mut entries = Vec::<(String, bool, bool)>::new();
    while let Some(entry) = directory
        .next_entry()
        .await
        .map_err(|error| error.to_string())?
    {
        let file_type = entry.file_type().await.map_err(|error| error.to_string())?;
        entries.push((
            entry.file_name().to_string_lossy().to_string(),
            file_type.is_dir(),
            file_type.is_symlink(),
        ));
    }
    entries.sort_by_key(|item| item.0.to_lowercase());
    let truncated = entries.len() > limit;
    let selected: Vec<String> = entries
        .iter()
        .take(limit)
        .map(|(name, directory, _)| {
            if *directory {
                format!("{name}/")
            } else {
                name.clone()
            }
        })
        .collect();
    Ok(json!({
        "content": selected.join("\n"),
        "entries": entries.iter().take(limit).map(|(name, directory, link)| json!({
            "name": name,
            "directory": directory,
            "link": link,
        })).collect::<Vec<_>>(),
        "truncated": truncated,
        "limit": limit,
    }))
}

/// 按 glob 搜索文件，遵守 gitignore。
///
/// Args:
///     root: 已授权搜索目录。
///     pattern: 相对路径 glob。
///     limit: 最大结果数。
///     cancel: 任务取消令牌。
fn find_files(
    root: &str,
    pattern: &str,
    limit: usize,
    cancel: &CancellationToken,
) -> Result<Value, String> {
    let root_path = PathBuf::from(root);
    if !root_path.is_dir() {
        return Err("device_find 的 path 必须是目录".to_string());
    }
    let glob = compile_glob(pattern)?;
    let mut paths = Vec::<String>::new();
    let mut truncated = false;
    for entry in walk_root(&root_path) {
        if cancel.is_cancelled() {
            return Err("操作已取消".to_string());
        }
        let Ok(entry) = entry else { continue };
        if entry.depth() == 0 {
            continue;
        }
        let Some(file_type) = entry.file_type() else {
            continue;
        };
        if !file_type.is_file() {
            continue;
        }
        let relative = entry
            .path()
            .strip_prefix(&root_path)
            .unwrap_or(entry.path());
        if !matches_glob(&glob, pattern, relative) {
            continue;
        }
        if paths.len() >= limit {
            truncated = true;
            break;
        }
        paths.push(display_path(relative));
    }
    paths.sort();
    Ok(json!({
        "content": paths.join("\n"),
        "paths": paths,
        "truncated": truncated,
        "limit": limit,
    }))
}

/// 搜索文件内容并返回路径、行号及上下文。
///
/// Args:
///     root: 已授权文件或目录。
///     pattern: 搜索模式。
///     glob: 可选文件过滤 glob。
///     ignore_case: 是否忽略大小写。
///     literal: 是否按字面量搜索。
///     context: 命中行前后行数。
///     limit: 最大命中行数。
///     cancel: 任务取消令牌。
fn grep_files(
    root: &str,
    pattern: &str,
    glob_pattern: Option<&str>,
    ignore_case: bool,
    literal: bool,
    context: usize,
    limit: usize,
    cancel: &CancellationToken,
) -> Result<Value, String> {
    let root_path = PathBuf::from(root);
    let search_root = if root_path.is_file() {
        root_path.parent().unwrap_or(Path::new("")).to_path_buf()
    } else if root_path.is_dir() {
        root_path.clone()
    } else {
        return Err("搜索路径不存在".to_string());
    };
    let regex_pattern = if literal {
        regex::escape(pattern)
    } else {
        pattern.to_string()
    };
    let regex = RegexBuilder::new(&regex_pattern)
        .case_insensitive(ignore_case)
        .build()
        .map_err(|error| format!("搜索模式不合法：{error}"))?;
    let glob = glob_pattern.map(compile_glob).transpose()?;
    let mut files = Vec::<PathBuf>::new();
    if root_path.is_file() {
        files.push(root_path);
    } else {
        for entry in walk_root(&root_path) {
            if cancel.is_cancelled() {
                return Err("操作已取消".to_string());
            }
            let Ok(entry) = entry else { continue };
            let Some(file_type) = entry.file_type() else {
                continue;
            };
            if !file_type.is_file() {
                continue;
            }
            let relative = entry
                .path()
                .strip_prefix(&root_path)
                .unwrap_or(entry.path());
            if let (Some(glob), Some(pattern)) = (&glob, glob_pattern) {
                if !matches_glob(glob, pattern, relative) {
                    continue;
                }
            }
            files.push(entry.path().to_path_buf());
        }
    }
    files.sort();
    let mut output_lines = Vec::<String>::new();
    let mut match_count = 0usize;
    let mut truncated = false;
    'files: for file in files {
        if cancel.is_cancelled() {
            return Err("操作已取消".to_string());
        }
        let Ok(bytes) = std::fs::read(&file) else {
            continue;
        };
        if bytes.len() as u64 > MAX_READ_FILE_BYTES || bytes.contains(&0) {
            continue;
        }
        let text = String::from_utf8_lossy(&bytes);
        let lines: Vec<&str> = text.lines().collect();
        let mut matched_lines = BTreeSet::<usize>::new();
        for (index, line) in lines.iter().enumerate() {
            if index % 256 == 0 && cancel.is_cancelled() {
                return Err("操作已取消".to_string());
            }
            if !regex.is_match(line) {
                continue;
            }
            if match_count >= limit {
                truncated = true;
                break 'files;
            }
            match_count += 1;
            matched_lines.insert(index);
        }
        if matched_lines.is_empty() {
            continue;
        }
        let mut display_lines = BTreeSet::<usize>::new();
        for index in &matched_lines {
            let start = index.saturating_sub(context);
            let end = (*index + context + 1).min(lines.len());
            display_lines.extend(start..end);
        }
        let relative = file.strip_prefix(&search_root).unwrap_or(&file);
        let shown = display_path(relative);
        for index in display_lines {
            let line = lines[index];
            let (line, line_truncated) = truncate_utf8(line, GREP_MAX_LINE_CHARS);
            let separator = if matched_lines.contains(&index) {
                ':'
            } else {
                '-'
            };
            output_lines.push(format!("{shown}{separator}{}{separator}{line}", index + 1));
            if line_truncated {
                truncated = true;
            }
        }
    }
    let (content, output_truncated) = join_limited(&output_lines, MAX_TOOL_TEXT_BYTES);
    Ok(json!({
        "content": content,
        "matches": match_count,
        "truncated": truncated || output_truncated,
        "limit": limit,
    }))
}

/// 等待子进程结束，持续推送合并输出并处理超时和取消。
///
/// Args:
///     child: 已启动子进程。
///     timeout: 超时秒数。
///     cancel: 取消令牌。
///     output: 输出增量回调。
async fn wait_process(
    mut child: Child,
    timeout: f64,
    cancel: CancellationToken,
    output: Arc<dyn Fn(String) + Send + Sync>,
) -> Result<Value, String> {
    let pid = child.id();
    let counter = Arc::new(AtomicUsize::new(0));
    let mut readers = Vec::new();
    if let Some(stdout) = child.stdout.take() {
        readers.push(tokio::spawn(read_stream(
            stdout,
            counter.clone(),
            output.clone(),
        )));
    }
    if let Some(stderr) = child.stderr.take() {
        readers.push(tokio::spawn(read_stream(
            stderr,
            counter.clone(),
            output.clone(),
        )));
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

#[derive(Clone, Copy)]
enum ShellKind {
    Bash,
    PowerShell,
}

impl ShellKind {
    /// 返回工具结果中的 Shell 名称。
    ///
    /// Args:
    ///     无。
    fn label(self) -> &'static str {
        match self {
            Self::Bash => "bash",
            Self::PowerShell => "powershell",
        }
    }
}

/// 返回指定 Shell 的候选可执行文件。
///
/// Args:
///     kind: Shell 类型。
fn shell_programs(kind: ShellKind) -> Vec<String> {
    match kind {
        ShellKind::Bash => {
            let mut values = vec!["bash".to_string()];
            #[cfg(windows)]
            {
                if let Ok(program_files) = std::env::var("ProgramFiles") {
                    values.push(format!(r"{program_files}\Git\bin\bash.exe"));
                }
                if let Ok(program_files) = std::env::var("ProgramFiles(x86)") {
                    values.push(format!(r"{program_files}\Git\bin\bash.exe"));
                }
            }
            values
        }
        ShellKind::PowerShell => {
            let mut values = vec!["pwsh".to_string(), "powershell".to_string()];
            #[cfg(windows)]
            {
                if let Ok(program_files) = std::env::var("ProgramFiles") {
                    values.push(format!(r"{program_files}\PowerShell\7\pwsh.exe"));
                }
                if let Ok(system_root) = std::env::var("SystemRoot") {
                    values.push(format!(
                        r"{system_root}\System32\WindowsPowerShell\v1.0\powershell.exe"
                    ));
                }
            }
            values
        }
    }
}

/// 解析请求的 Shell 模式。
///
/// Args:
///     requested: auto、bash 或 powershell。
fn shell_kinds(requested: &str) -> Result<Vec<ShellKind>, String> {
    match requested {
        "auto" => {
            if cfg!(windows) {
                Ok(vec![ShellKind::PowerShell, ShellKind::Bash])
            } else {
                Ok(vec![ShellKind::Bash])
            }
        }
        "bash" => Ok(vec![ShellKind::Bash]),
        "powershell" => Ok(vec![ShellKind::PowerShell]),
        _ => Err("shell 必须是 auto、bash 或 powershell".to_string()),
    }
}

/// 使用合并后的 device_shell 入口执行命令。
///
/// Args:
///     command_text: 完整 Shell 命令。
///     requested: Shell 模式。
///     cwd: 已授权工作目录。
///     timeout: 超时秒数。
///     cancel: 取消令牌。
///     output: 输出增量回调。
async fn run_shell(
    command_text: &str,
    requested: &str,
    cwd: &str,
    timeout: f64,
    cancel: CancellationToken,
    output: Arc<dyn Fn(String) + Send + Sync>,
) -> Result<Value, String> {
    for kind in shell_kinds(requested)? {
        for program in shell_programs(kind) {
            let mut command = Command::new(&program);
            match kind {
                ShellKind::Bash => {
                    command.args(["-lc", command_text]);
                }
                ShellKind::PowerShell => {
                    let wrapped =
                        format!("{POWERSHELL_UTF8_PREFIX}{command_text}{POWERSHELL_EXIT_SUFFIX}");
                    command.args([
                        "-NoProfile",
                        "-NonInteractive",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-Command",
                        &wrapped,
                    ]);
                }
            }
            command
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
            match command.spawn() {
                Ok(child) => {
                    let mut result = wait_process(child, timeout, cancel, output).await?;
                    result["shell"] = json!(kind.label());
                    return Ok(result);
                }
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => continue,
                Err(error) => return Err(format!("Shell 启动失败：{error}")),
            }
        }
    }
    Err("未找到可用的 Bash 或 PowerShell".to_string())
}

/// 兼容旧任务，直接执行程序与参数数组。
///
/// Args:
///     program: 可执行程序。
///     argv: 参数数组。
///     cwd: 已授权工作目录。
///     timeout: 超时秒数。
///     cancel: 取消令牌。
///     output: 输出增量回调。
async fn run_direct(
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
    let child = command
        .spawn()
        .map_err(|_| "程序启动失败，请检查程序是否安装".to_string())?;
    wait_process(child, timeout, cancel, output).await
}

/// 执行本机操作，路径解析后再次校验权限。
///
/// Args:
///     task: 待执行设备任务。
///     policy: 当前本机权限快照。
///     cancel: 取消令牌。
///     output: 命令输出增量回调。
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
    let operation = task.operation.as_str();
    let default_root = policy().roots.first().cloned().unwrap_or_default();
    let input = match operation {
        "shell" | "run_command" => args
            .get("cwd")
            .and_then(Value::as_str)
            .filter(|value| !value.is_empty())
            .unwrap_or(&default_root),
        _ => args
            .get("path")
            .and_then(Value::as_str)
            .filter(|value| !value.is_empty())
            .unwrap_or(&default_root),
    };
    let writing = matches!(operation, "write" | "write_file");
    let filename = authorized_path(input, &policy().roots, writing).await?;
    assert_permission(task, &policy(), now_ms())?;
    if cancel.is_cancelled() {
        return Err("操作已取消".to_string());
    }

    match operation {
        "ls" | "list_files" => {
            let limit = integer_argument(args, "limit", DEFAULT_LS_LIMIT, 1, 5000)?;
            list_directory(&filename, limit).await
        }
        "read" | "read_file" => {
            let offset = integer_argument(args, "offset", 1, 1, usize::MAX)?;
            let limit = args
                .get("limit")
                .and_then(Value::as_u64)
                .map(|value| value as usize);
            read_file(&filename, offset, limit).await
        }
        "write" | "write_file" => {
            let content = required_string(args, "content")?;
            write_text(&filename, content).await
        }
        "edit" => {
            let edits = args
                .get("edits")
                .and_then(Value::as_array)
                .ok_or_else(|| "edits 必须是数组".to_string())?;
            edit_text(&filename, edits).await
        }
        "grep" => {
            let pattern = required_string(args, "pattern")?.to_string();
            let glob = args
                .get("glob")
                .and_then(Value::as_str)
                .filter(|value| !value.is_empty())
                .map(str::to_string);
            let ignore_case = args
                .get("ignore_case")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let literal = args
                .get("literal")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let context = integer_argument(args, "context", 0, 0, 20)?;
            let limit = integer_argument(args, "limit", DEFAULT_GREP_LIMIT, 1, 1000)?;
            let search_cancel = cancel.clone();
            tokio::task::spawn_blocking(move || {
                grep_files(
                    &filename,
                    &pattern,
                    glob.as_deref(),
                    ignore_case,
                    literal,
                    context,
                    limit,
                    &search_cancel,
                )
            })
            .await
            .map_err(|error| format!("内容搜索任务失败：{error}"))?
        }
        "find" => {
            let pattern = required_string(args, "pattern")?.to_string();
            let limit = integer_argument(args, "limit", DEFAULT_FIND_LIMIT, 1, 10000)?;
            let search_cancel = cancel.clone();
            tokio::task::spawn_blocking(move || {
                find_files(&filename, &pattern, limit, &search_cancel)
            })
            .await
            .map_err(|error| format!("文件查找任务失败：{error}"))?
        }
        "shell" => {
            let command = required_string(args, "command")?;
            let requested = args.get("shell").and_then(Value::as_str).unwrap_or("auto");
            let timeout = args
                .get("timeout")
                .and_then(|value| {
                    value
                        .as_f64()
                        .or_else(|| value.as_str().and_then(|text| text.parse().ok()))
                })
                .filter(|value| *value != 0.0 && value.is_finite())
                .unwrap_or(60.0)
                .clamp(1.0, 300.0);
            run_shell(
                command,
                requested,
                &filename,
                timeout,
                cancel,
                Arc::new(output),
            )
            .await
        }
        "run_command" => {
            let program = required_string(args, "program")?;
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
                .and_then(|value| {
                    value
                        .as_f64()
                        .or_else(|| value.as_str().and_then(|text| text.parse().ok()))
                })
                .filter(|value| *value != 0.0 && value.is_finite())
                .unwrap_or(60.0)
                .clamp(1.0, 300.0);
            run_direct(program, &argv, &filename, timeout, cancel, Arc::new(output)).await
        }
        _ => Err("本机未授权此操作".to_string()),
    }
}

/// 持续读取子进程输出并推送给设备任务。
///
/// Args:
///     stream: 标准输出或错误流。
///     counter: 已输出字节计数。
///     output: 输出增量回调。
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

/// 结束指定进程及其子进程树。
///
/// Args:
///     pid: 子进程标识。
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
        command.args(["-KILL", &format!("-{pid}")]);
        if command.status().await.is_err() {
            let _ = Command::new("kill")
                .args(["-KILL", &pid.to_string()])
                .status()
                .await;
        }
    }
}
