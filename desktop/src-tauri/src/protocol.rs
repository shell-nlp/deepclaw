use serde::{Deserialize, Serialize};
use serde_json::Value;

pub const TERMINAL_STATUSES: [&str; 5] =
    ["succeeded", "failed", "cancelled", "rejected", "uncertain"];
pub const DEVICE_TOOLS: [&str; 7] = ["read", "write", "edit", "shell", "grep", "find", "ls"];

fn default_capabilities() -> Vec<String> {
    DEVICE_TOOLS
        .iter()
        .map(|tool| (*tool).to_string())
        .collect()
}

/// 将新旧权限标识统一展开为具体的本机工具列表
///
/// Args:
///     capabilities: 可能包含具体工具名或旧版权限组名的权限列表。
pub fn normalize_capabilities(capabilities: &[String]) -> Vec<String> {
    DEVICE_TOOLS
        .iter()
        .filter(|tool| {
            capabilities
                .iter()
                .any(|capability| match capability.as_str() {
                    "files.read" => matches!(**tool, "read" | "grep" | "find" | "ls"),
                    "files.write" => matches!(**tool, "write" | "edit"),
                    "command.run" => **tool == "shell",
                    value => value == **tool,
                })
        })
        .map(|tool| (*tool).to_string())
        .collect()
}

/// 判断权限字段是否为支持的具体工具或旧版权限组。
///
/// Args:
///     capability: 待校验的权限标识。
pub fn is_supported_capability(capability: &str) -> bool {
    matches!(
        capability,
        "files.read"
            | "files.write"
            | "command.run"
            | "read"
            | "write"
            | "edit"
            | "shell"
            | "grep"
            | "find"
            | "ls"
    )
}

pub fn is_terminal(status: &str) -> bool {
    TERMINAL_STATUSES.contains(&status)
}

fn default_approval_mode() -> String {
    "confirm".to_string()
}

fn default_execute_type() -> String {
    "execute".to_string()
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Policy {
    pub enabled: bool,
    pub revision: i64,
    #[serde(default = "default_capabilities")]
    pub capabilities: Vec<String>,
    #[serde(default)]
    pub roots: Vec<String>,
    #[serde(rename = "approvalMode", default = "default_approval_mode")]
    pub approval_mode: String,
}

impl Default for Policy {
    fn default() -> Self {
        Self {
            enabled: false,
            revision: 0,
            capabilities: default_capabilities(),
            roots: Vec::new(),
            approval_mode: "confirm".to_string(),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ExecuteTask {
    #[serde(rename = "type", default = "default_execute_type")]
    pub kind: String,
    pub task_id: String,
    pub revision: i64,
    #[serde(default)]
    pub operation: String,
    #[serde(default)]
    pub arguments: Value,
    pub expires_at: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct LocalTask {
    #[serde(flatten)]
    pub task: ExecuteTask,
    pub status: String,
    #[serde(default)]
    pub output: String,
    #[serde(default)]
    pub result: Option<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub approval: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TaskEvent {
    #[serde(rename = "type")]
    pub kind: String,
    pub task_id: String,
    pub sequence: i64,
    pub status: String,
    pub output: String,
    pub result: Option<Value>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Credentials {
    pub server: String,
    pub device_id: String,
    pub token: String,
    pub name: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DesktopState {
    pub server: String,
    pub name: String,
    pub paired: bool,
    pub connected: bool,
    pub policy: Policy,
    pub tasks: Vec<LocalTask>,
    pub error: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct PolicyChange {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub allow_write: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub allow_command: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tools: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub approval_mode: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DesktopUpdateState {
    pub current_version: String,
    pub status: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub latest_version: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub percent: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub last_checked_at: Option<i64>,
    pub message: String,
}

impl DesktopUpdateState {
    pub fn new(current_version: &str, supported: bool) -> Self {
        Self {
            current_version: current_version.to_string(),
            status: if supported { "idle" } else { "unsupported" }.to_string(),
            latest_version: None,
            percent: None,
            last_checked_at: None,
            message: if supported {
                "配对服务器后，每分钟自动检查更新。"
            } else if cfg!(target_os = "windows") {
                "开发环境不安装更新，请使用 Windows 安装版。"
            } else {
                "当前平台暂不支持自动更新，请重新下载安装包覆盖安装。"
            }
            .to_string(),
        }
    }
}
