pub mod executor;
pub mod journal;
pub mod permissions;
pub mod protocol;
pub mod runner;
pub mod secure;
pub mod updates;

use std::collections::HashSet;
#[cfg(windows)]
use std::path::Path;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::Value;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, State, WindowEvent};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_notification::NotificationExt;

use crate::journal::Journal;
use crate::permissions::{server_url, validate_policy_change};
use crate::protocol::{Credentials, DesktopState, DesktopUpdateState, PolicyChange};
use crate::runner::{ChangedCallback, PolicyPatch, Runner};
use crate::updates::{DesktopUpdates, LaunchInstaller, PrepareInstall, UpdateChanged};

struct AppState {
    journal: Arc<Journal>,
    runner: Arc<Runner>,
    updates: Arc<DesktopUpdates>,
    exiting: AtomicBool,
}

fn platform_name() -> &'static str {
    if cfg!(target_os = "windows") {
        "win32"
    } else if cfg!(target_os = "macos") {
        "darwin"
    } else {
        "linux"
    }
}

fn resolve_user_data_dir(app: &AppHandle) -> PathBuf {
    let args: Vec<String> = std::env::args().collect();
    let mut override_dir: Option<PathBuf> = None;
    let mut index = 0;
    while index < args.len() {
        let arg = &args[index];
        if let Some(value) = arg.strip_prefix("--user-data-dir=") {
            let path = PathBuf::from(value);
            if path.is_absolute() {
                override_dir = Some(path);
            }
        } else if arg == "--user-data-dir" && index + 1 < args.len() {
            let path = PathBuf::from(&args[index + 1]);
            if path.is_absolute() {
                override_dir = Some(path);
            }
            index += 1;
        }
        index += 1;
    }
    let directory = override_dir.unwrap_or_else(|| {
        if cfg!(target_os = "windows") {
            std::env::var_os("APPDATA")
                .map(PathBuf::from)
                .map(|base| base.join("deepclaw-desktop"))
                .or_else(|| app.path().app_data_dir().ok())
                .unwrap_or_else(|| std::env::temp_dir().join("deepclaw-desktop"))
        } else if cfg!(target_os = "macos") {
            std::env::var_os("HOME")
                .map(PathBuf::from)
                .map(|base| {
                    base.join("Library")
                        .join("Application Support")
                        .join("deepclaw-desktop")
                })
                .or_else(|| app.path().app_data_dir().ok())
                .unwrap_or_else(|| std::env::temp_dir().join("deepclaw-desktop"))
        } else {
            std::env::var_os("XDG_CONFIG_HOME")
                .map(PathBuf::from)
                .or_else(|| {
                    std::env::var_os("HOME").map(|base| PathBuf::from(base).join(".config"))
                })
                .map(|base| base.join("deepclaw-desktop"))
                .or_else(|| app.path().app_data_dir().ok())
                .unwrap_or_else(|| std::env::temp_dir().join("deepclaw-desktop"))
        }
    });
    let _ = std::fs::create_dir_all(&directory);
    directory
}

/// 启动 Windows 更新辅助脚本，等待当前进程退出后安装并重启。
/// Args:
///     installer: 已下载并校验的安装程序路径。
///     current_exe: 当前本机助手可执行文件路径。
///     parent_pid: 当前本机助手进程标识。
#[cfg(windows)]
fn launch_windows_update_helper(
    installer: &Path,
    current_exe: &Path,
    parent_pid: u32,
) -> Result<(), String> {
    let script = r#"param(
    [Parameter(Mandatory = $true)][int]$ParentPid,
    [Parameter(Mandatory = $true)][string]$Installer,
    [Parameter(Mandatory = $true)][string]$CurrentExe
)
$deadline = (Get-Date).AddSeconds(30)
while ((Get-Process -Id $ParentPid -ErrorAction SilentlyContinue) -and ((Get-Date) -lt $deadline)) {
    Start-Sleep -Milliseconds 200
}
Start-Sleep -Milliseconds 500
$installerStart = [System.Diagnostics.ProcessStartInfo]::new()
$installerStart.FileName = $Installer
$installerStart.Arguments = '/S /UPDATE'
$installerStart.UseShellExecute = $false
$installerStart.CreateNoWindow = $true
$installerStart.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
$installerProcess = [System.Diagnostics.Process]::Start($installerStart)
if (-not $installerProcess.WaitForExit(300000)) {
    Stop-Process -Id $installerProcess.Id -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2
if (-not (Get-Process -Name 'deepclaw-desktop' -ErrorAction SilentlyContinue)) {
    $appStart = [System.Diagnostics.ProcessStartInfo]::new()
    $appStart.FileName = $CurrentExe
    $appStart.WorkingDirectory = [System.IO.Path]::GetDirectoryName($CurrentExe)
    $appStart.UseShellExecute = $false
    $appStart.CreateNoWindow = $true
    [System.Diagnostics.Process]::Start($appStart) | Out-Null
}
"#;
    let helper = std::env::temp_dir().join(format!("deepclaw-update-{parent_pid}.ps1"));
    std::fs::write(&helper, script).map_err(|_| "无法准备更新安装程序".to_string())?;
    let parent = parent_pid.to_string();
    let installer = installer.to_string_lossy().to_string();
    let current_exe = current_exe.to_string_lossy().to_string();
    let mut command = std::process::Command::new("powershell.exe");
    command.args([
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        helper.to_string_lossy().as_ref(),
        "-ParentPid",
        parent.as_str(),
        "-Installer",
        installer.as_str(),
        "-CurrentExe",
        current_exe.as_str(),
    ]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command
        .spawn()
        .map_err(|_| "无法启动更新安装程序，请检查安全软件或安装包权限".to_string())?;
    Ok(())
}

#[cfg(not(windows))]
fn launch_windows_update_helper(
    _installer: &std::path::Path,
    _current_exe: &std::path::Path,
    _parent_pid: u32,
) -> Result<(), String> {
    Err("当前平台不支持 Windows 更新安装".to_string())
}
/// 配置 WebView2 独立数据目录，避免 Windows 更新后默认目录被旧进程锁定。
/// Args:
///     无。
fn configure_webview_data_directory() {
    #[cfg(windows)]
    {
        if std::env::var_os("WEBVIEW2_USER_DATA_FOLDER").is_none() {
            if let Some(local_app_data) = std::env::var_os("LOCALAPPDATA") {
                let directory = PathBuf::from(local_app_data)
                    .join("com.deepclaw.assistant")
                    .join("webview2");
                if std::fs::create_dir_all(&directory).is_ok() {
                    std::env::set_var("WEBVIEW2_USER_DATA_FOLDER", directory);
                }
            }
        }
    }
}

fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn request_exit(app: &AppHandle) {
    let Some(state) = app.try_state::<AppState>() else {
        app.exit(0);
        return;
    };
    if state.exiting.swap(true, Ordering::SeqCst) {
        return;
    }
    let updates = state.updates.clone();
    let runner = state.runner.clone();
    let handle = app.clone();
    tauri::async_runtime::spawn(async move {
        updates.dispose();
        runner.shutdown().await;
        handle.exit(0);
    });
}

#[tauri::command]
fn device_state(state: State<'_, AppState>) -> Result<DesktopState, String> {
    let mut value = state.runner.state();
    if value.name.is_empty() {
        value.name = hostname::get()
            .ok()
            .and_then(|name| name.into_string().ok())
            .unwrap_or_else(|| "我的电脑".to_string());
    }
    Ok(value)
}

#[tauri::command]
async fn device_pair(
    state: State<'_, AppState>,
    server: String,
    code: String,
    name: String,
) -> Result<(), String> {
    let updates = state.updates.clone();
    let runner = state.runner.clone();
    let journal = state.journal.clone();
    if updates.busy() {
        return Err("正在更新，请完成后再配对".to_string());
    }
    if runner.credentials().is_some() {
        return Err("请先解绑当前设备".to_string());
    }
    if code.chars().count() > 128 || name.trim().is_empty() || name.chars().count() > 80 {
        return Err("请填写服务器地址、配对码和设备名称".to_string());
    }
    if !secure::available() {
        return Err("系统凭据加密不可用，无法安全保存设备凭据".to_string());
    }
    let origin = server_url(&server)?;
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(15))
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .map_err(|_| "配对失败，请检查服务器地址和网络".to_string())?;
    let response = client
        .post(format!(
            "{}/api/devices/pairings/claim",
            origin.trim_end_matches('/')
        ))
        .json(&serde_json::json!({
            "code": code.trim(),
            "name": name.trim(),
            "platform": platform_name(),
        }))
        .send()
        .await
        .map_err(|_| "配对失败，请检查服务器地址和网络".to_string())?;
    if !response.status().is_success() {
        return Err("配对失败，配对码可能已过期，请在网页重新生成".to_string());
    }
    let data: Value = response
        .json()
        .await
        .map_err(|_| "服务器返回的配对信息不完整".to_string())?;
    let device_id = data
        .get("device_id")
        .and_then(Value::as_str)
        .ok_or_else(|| "服务器返回的配对信息不完整".to_string())?
        .to_string();
    let token = data
        .get("token")
        .and_then(Value::as_str)
        .ok_or_else(|| "服务器返回的配对信息不完整".to_string())?
        .to_string();
    let credentials = Credentials {
        server: origin.clone(),
        device_id,
        token,
        name: name.trim().to_string(),
    };
    let encoded = serde_json::to_string(&credentials).map_err(|error| error.to_string())?;
    let encrypted = secure::encrypt(&encoded)?;
    journal.set_string("credentials", Some(&encrypted))?;
    runner.start(credentials)?;
    updates.set_server(Some(&origin))?;
    runner.notify_changed();
    Ok(())
}

#[tauri::command]
fn device_policy(state: State<'_, AppState>, input: Value) -> Result<(), String> {
    let change: PolicyChange = validate_policy_change(&input)?;
    state.runner.update_policy(PolicyPatch::from(change))
}

#[tauri::command]
async fn device_add_root(app: AppHandle, state: State<'_, AppState>) -> Result<(), String> {
    let (sender, receiver) = tokio::sync::oneshot::channel();
    app.dialog()
        .file()
        .set_title("选择允许智能体访问的目录")
        .pick_folder(move |folder| {
            let _ = sender.send(folder);
        });
    let Some(folder) = receiver.await.map_err(|_| "目录选择失败".to_string())? else {
        return Ok(());
    };
    let Some(path) = folder.into_path().ok() else {
        return Ok(());
    };
    let mut roots = state.runner.policy().roots;
    let value = path.to_string_lossy().to_string();
    if !roots.contains(&value) {
        roots.push(value);
    }
    roots.truncate(32);
    state.runner.update_policy(PolicyPatch {
        roots: Some(roots),
        ..Default::default()
    })
}

#[tauri::command]
fn device_remove_root(state: State<'_, AppState>, root: String) -> Result<(), String> {
    let roots = state
        .runner
        .policy()
        .roots
        .into_iter()
        .filter(|value| value != &root)
        .collect();
    state.runner.update_policy(PolicyPatch {
        roots: Some(roots),
        ..Default::default()
    })
}

#[tauri::command]
fn device_decide(state: State<'_, AppState>, id: String, approve: bool) -> Result<(), String> {
    let runner = state.runner.clone();
    tauri::async_runtime::spawn(async move {
        if let Err(error) = runner.decide(&id, approve).await {
            runner.set_error(error);
            runner.notify_changed();
        }
    });
    Ok(())
}

#[tauri::command]
fn device_cancel(state: State<'_, AppState>, id: String) -> Result<(), String> {
    state.runner.cancel(&id);
    Ok(())
}

#[tauri::command]
fn device_unpair(state: State<'_, AppState>) -> Result<(), String> {
    state.updates.set_server(None)?;
    state.runner.stop();
    state.journal.set_string("credentials", None)?;
    secure::clear();
    state.runner.clear_credentials();
    state.runner.notify_changed();
    Ok(())
}

#[tauri::command]
fn device_update_state(state: State<'_, AppState>) -> Result<DesktopUpdateState, String> {
    Ok(state.updates.snapshot())
}

#[tauri::command]
async fn device_check_update(state: State<'_, AppState>) -> Result<(), String> {
    let updates = state.updates.clone();
    updates.check().await;
    Ok(())
}

#[tauri::command]
async fn device_download_update(state: State<'_, AppState>) -> Result<(), String> {
    let updates = state.updates.clone();
    updates.download().await;
    Ok(())
}

#[tauri::command]
async fn device_install_update(state: State<'_, AppState>) -> Result<(), String> {
    let updates = state.updates.clone();
    updates.install().await;
    Ok(())
}

pub fn run() {
    configure_webview_data_directory();
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_window(app);
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .invoke_handler(tauri::generate_handler![
            device_state,
            device_pair,
            device_policy,
            device_add_root,
            device_remove_root,
            device_decide,
            device_cancel,
            device_unpair,
            device_update_state,
            device_check_update,
            device_download_update,
            device_install_update,
        ])
        .setup(|app| {
            let directory = resolve_user_data_dir(app.handle());
            let journal = Arc::new(Journal::open(&directory.join("device.db"))?);
            let app_for_runner = app.handle().clone();
            let notified = Arc::new(Mutex::new(HashSet::<String>::new()));
            let runner_changed: ChangedCallback = Arc::new(move |state: DesktopState| {
                let _ = app_for_runner.emit("device:changed", &state);
                let mut seen = notified.lock().unwrap();
                for task in &state.tasks {
                    if task.status == "awaiting_approval"
                        && matches!(
                            task.task.operation.as_str(),
                            "write" | "edit" | "shell" | "write_file" | "run_command"
                        )
                        && !seen.contains(&task.task.task_id)
                    {
                        seen.insert(task.task.task_id.clone());
                        let _ = app_for_runner
                            .notification()
                            .builder()
                            .title("本机操作等待确认")
                            .body("打开 DeepClaw 本机助手，核对操作参数后批准或拒绝。")
                            .show();
                    }
                }
            });
            let runner = Arc::new(Runner::new(journal.clone(), runner_changed));

            let app_for_updates = app.handle().clone();
            let update_notified = Arc::new(Mutex::new(HashSet::<String>::new()));
            let update_changed: UpdateChanged = Arc::new(move |state: DesktopUpdateState| {
                let _ = app_for_updates.emit("device:update-changed", &state);
                if state.status == "available" {
                    if let Some(version) = state.latest_version.clone() {
                        let mut seen = update_notified.lock().unwrap();
                        if !seen.contains(&version) {
                            seen.insert(version.clone());
                            let _ = app_for_updates
                                .notification()
                                .builder()
                                .title(format!("DeepClaw {} 已发布", version))
                                .body("打开本机助手查看。点击“下载更新”后才会下载文件。")
                                .show();
                        }
                    }
                } else if state.status == "ready" {
                    if let Some(version) = state.latest_version.clone() {
                        let key = format!("ready:{version}");
                        let mut seen = update_notified.lock().unwrap();
                        if !seen.contains(&key) {
                            seen.insert(key);
                            let _ = app_for_updates
                                .notification()
                                .builder()
                                .title(format!("DeepClaw {} 下载完成", version))
                                .body("打开本机助手，点击“安装并重启”自动安装并重启。")
                                .show();
                        }
                    }
                }
            });
            let prepare_runner = runner.clone();
            let prepare_install: PrepareInstall = Arc::new(move || {
                let runner = prepare_runner.clone();
                Box::pin(async move {
                    runner.shutdown().await;
                })
            });
            let launch_app = app.handle().clone();
            let current_exe =
                std::env::current_exe().map_err(|_| "无法读取本机助手安装路径".to_string())?;
            let parent_pid = std::process::id();
            let launch_installer: LaunchInstaller = Arc::new(move |path: PathBuf| {
                launch_windows_update_helper(&path, &current_exe, parent_pid)?;
                launch_app.exit(0);
                Ok(())
            });
            let updates = DesktopUpdates::new(
                env!("CARGO_PKG_VERSION"),
                cfg!(all(windows, not(debug_assertions))),
                update_changed,
                prepare_install,
                launch_installer,
            );

            app.manage(AppState {
                journal: journal.clone(),
                runner: runner.clone(),
                updates: updates.clone(),
                exiting: AtomicBool::new(false),
            });

            let open = MenuItem::with_id(app, "open", "打开本机助手", true, None::<&str>)?;
            let disable = MenuItem::with_id(app, "disable", "关闭本机访问", true, None::<&str>)?;
            let separator = PredefinedMenuItem::separator(app)?;
            let quit = MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &disable, &separator, &quit])?;
            let icon = app.default_window_icon().cloned().ok_or("缺少应用图标")?;
            TrayIconBuilder::with_id("main")
                .icon(icon)
                .tooltip("DeepClaw 本机助手")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "open" => show_window(app),
                    "disable" => {
                        if let Some(state) = app.try_state::<AppState>() {
                            let _ = state.runner.update_policy(PolicyPatch {
                                enabled: Some(false),
                                ..Default::default()
                            });
                        }
                    }
                    "quit" => request_exit(app),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::DoubleClick {
                        button: MouseButton::Left,
                        ..
                    } = event
                    {
                        show_window(tray.app_handle());
                    }
                })
                .build(app)?;

            let boot_runner = runner.clone();
            let boot_updates = updates.clone();
            let boot_journal = journal.clone();
            tauri::async_runtime::spawn(async move {
                let Some(encrypted) = boot_journal.get_string("credentials") else {
                    return;
                };
                let result = secure::decrypt(&encrypted)
                    .and_then(|plain| {
                        serde_json::from_str::<Credentials>(&plain)
                            .map_err(|_| "设备凭据无法读取，请重新配对".to_string())
                    })
                    .and_then(|credentials| {
                        let server = credentials.server.clone();
                        boot_runner.start(credentials)?;
                        Ok(server)
                    });
                match result {
                    Ok(server) => {
                        let _ = boot_updates.set_server(Some(&server));
                    }
                    Err(_) => {
                        boot_runner.set_error("设备凭据无法读取，请重新配对".to_string());
                        boot_runner.notify_changed();
                    }
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| {
            if let tauri::RunEvent::ExitRequested { api, .. } = event {
                if let Some(state) = app.try_state::<AppState>() {
                    if !state.exiting.load(Ordering::SeqCst) {
                        api.prevent_exit();
                        request_exit(app);
                    }
                }
            }
        });
}
