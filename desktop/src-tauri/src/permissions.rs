use std::ffi::OsString;
use std::net::{Ipv4Addr, Ipv6Addr};
use std::path::{Path, PathBuf};

use serde_json::Value;
use url::{Host, Url};

use crate::protocol::{normalize_capabilities, ExecuteTask, Policy, PolicyChange, DEVICE_TOOLS};

pub fn is_approval_mode(value: &str) -> bool {
    matches!(value, "confirm" | "auto")
}

/// 校验来自本机界面的权限修改，禁止未知字段和非法模式。
pub fn validate_policy_change(change: &Value) -> Result<PolicyChange, String> {
    let invalid = || "授权参数不合法".to_string();
    let object = change.as_object().ok_or_else(invalid)?;
    let mut result = PolicyChange::default();
    for (key, value) in object {
        match key.as_str() {
            "approvalMode" => {
                let mode = value.as_str().ok_or_else(invalid)?;
                if !is_approval_mode(mode) {
                    return Err(invalid());
                }
                result.approval_mode = Some(mode.to_string());
            }
            "enabled" | "allowWrite" | "allowCommand" => {
                let flag = value.as_bool().ok_or_else(invalid)?;
                match key.as_str() {
                    "enabled" => result.enabled = Some(flag),
                    "allowWrite" => result.allow_write = Some(flag),
                    _ => result.allow_command = Some(flag),
                }
            }
            "tools" => {
                let tools = value.as_array().ok_or_else(invalid)?;
                let mut seen = Vec::with_capacity(tools.len());
                for tool in tools {
                    let tool = tool.as_str().ok_or_else(invalid)?;
                    if !DEVICE_TOOLS.contains(&tool) || seen.iter().any(|item| item == tool) {
                        return Err(invalid());
                    }
                    seen.push(tool.to_string());
                }
                result.tools = Some(seen);
            }
            _ => return Err(invalid()),
        }
    }
    Ok(result)
}

/// 根据本机模式判定是否逐次询问，未知值按请求批准处理。
pub fn requires_approval(operation: &str, mode: Option<&str>) -> bool {
    if matches!(
        operation,
        "read" | "grep" | "find" | "ls" | "read_file" | "list_files"
    ) {
        return false;
    }
    if matches!(operation, "write" | "edit" | "write_file") {
        return mode != Some("auto");
    }
    !matches!(operation, "shell" | "run_command") || mode != Some("auto")
}

fn capability_for(operation: &str) -> Option<&'static str> {
    match operation {
        "read" | "read_file" => Some("read"),
        "write" | "write_file" => Some("write"),
        "edit" => Some("edit"),
        "shell" | "run_command" => Some("shell"),
        "grep" => Some("grep"),
        "find" => Some("find"),
        "ls" | "list_files" => Some("ls"),
        _ => None,
    }
}

/// 校验本机开关、权限版本和任务期限。
pub fn assert_permission(task: &ExecuteTask, policy: &Policy, now_ms: i64) -> Result<(), String> {
    if !policy.enabled || policy.revision != task.revision {
        return Err("本机访问已关闭或授权已变更".to_string());
    }
    let tool = capability_for(&task.operation).ok_or_else(|| "本机未授权此操作".to_string())?;
    let capabilities = normalize_capabilities(&policy.capabilities);
    if !capabilities.iter().any(|item| item == tool) {
        return Err("本机未授权此操作".to_string());
    }
    if now_ms as f64 >= task.expires_at * 1000.0 {
        return Err("任务已过期，请重新发起".to_string());
    }
    Ok(())
}

fn is_absolute_input(input: &str) -> bool {
    if input.starts_with('/') || input.starts_with('\\') {
        return true;
    }
    Path::new(input).is_absolute()
}

fn strip_verbatim(path: PathBuf) -> PathBuf {
    let text = path.to_string_lossy();
    if let Some(rest) = text.strip_prefix(r"\\?\UNC\") {
        return PathBuf::from(format!(r"\\{}", rest));
    }
    if let Some(rest) = text.strip_prefix(r"\\?\") {
        return PathBuf::from(rest);
    }
    path
}

fn canonicalize(path: &Path) -> std::io::Result<PathBuf> {
    dunce::canonicalize(path).map(strip_verbatim)
}

/// 规范化绝对路径中的当前目录和父目录，同时保留盘符与根目录。
///
/// Args:
///     path: 已解析为绝对路径的输入。
fn normalize_absolute(path: &Path) -> Result<PathBuf, String> {
    let mut normalized = PathBuf::new();
    for component in path.components() {
        match component {
            std::path::Component::Prefix(prefix) => normalized.push(prefix.as_os_str()),
            std::path::Component::RootDir => normalized.push(component.as_os_str()),
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                if !normalized.pop() {
                    return Err("路径不存在或不可访问".to_string());
                }
            }
            std::path::Component::Normal(value) => normalized.push(value),
        }
    }
    Ok(normalized)
}

/// 使用真实路径校验目录边界，阻止路径穿越与链接越界。
pub async fn authorized_path(
    input: &str,
    roots: &[String],
    writing: bool,
) -> Result<String, String> {
    if input.contains('\0') || !is_absolute_input(input) {
        return Err("需要授权目录内的绝对路径".to_string());
    }
    let resolved =
        std::path::absolute(Path::new(input)).map_err(|_| "路径不存在或不可访问".to_string())?;
    let normalized = normalize_absolute(&resolved)?;
    let mut existing = normalized.clone();
    let mut missing = Vec::<OsString>::new();
    while !existing.exists() {
        let name = existing
            .file_name()
            .ok_or_else(|| "路径不存在或不可访问".to_string())?;
        missing.push(name.to_os_string());
        existing = existing
            .parent()
            .ok_or_else(|| "路径不存在或不可访问".to_string())?
            .to_path_buf();
    }
    if !writing && !missing.is_empty() {
        return Err("路径不存在或不可访问".to_string());
    }
    let mut real = canonicalize(&existing).map_err(|_| "路径不存在或不可访问".to_string())?;
    for component in missing.iter().rev() {
        real.push(component);
    }
    for root in roots {
        let base = canonicalize(Path::new(root)).map_err(|_| "路径不存在或不可访问".to_string())?;
        if real == base || real.strip_prefix(&base).is_ok() {
            return Ok(real.to_string_lossy().to_string());
        }
    }
    Err("此路径不在已授权目录内".to_string())
}

/// 只允许 HTTPS 服务端，本机开发可以使用回环 HTTP。
pub fn server_url(input: &str) -> Result<String, String> {
    let url = Url::parse(input).map_err(|_| "请输入有效的服务器地址".to_string())?;
    let has_credentials = !url.username().is_empty() || url.password().is_some();
    let has_query = url.query().map(|value| !value.is_empty()).unwrap_or(false);
    let has_hash = url
        .fragment()
        .map(|value| !value.is_empty())
        .unwrap_or(false);
    if has_credentials || has_query || has_hash || url.path() != "/" {
        return Err("请输入不包含路径和凭据的服务器地址".to_string());
    }
    let loopback = match url.host() {
        Some(Host::Domain(domain)) => domain == "localhost",
        Some(Host::Ipv4(ip)) => ip == Ipv4Addr::LOCALHOST,
        Some(Host::Ipv6(ip)) => ip == Ipv6Addr::LOCALHOST,
        None => false,
    };
    if url.scheme() != "https" && !(url.scheme() == "http" && loopback) {
        return Err("远程服务器必须使用 HTTPS".to_string());
    }
    Ok(url.origin().ascii_serialization())
}
