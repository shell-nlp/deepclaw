use std::future::Future;
use std::path::PathBuf;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use base64::engine::general_purpose::STANDARD as BASE64;
use base64::Engine;
use futures_util::StreamExt;
use semver::Version;
use serde_json::Value;
use sha2::{Digest, Sha512};
use tokio::io::AsyncWriteExt;

use crate::executor::now_ms;
use crate::permissions::server_url;
use crate::protocol::DesktopUpdateState;

pub const UPDATE_INTERVAL: Duration = Duration::from_secs(60);
pub const WINDOWS_INSTALLER_ARGUMENTS: [&str; 2] = ["/S", "/UPDATE"];

/// 返回 Windows 更新安装器的静默和更新模式参数；重启由独立辅助脚本负责。
///
/// Args:
///     无。
pub fn windows_installer_arguments() -> &'static [&'static str] {
    &WINDOWS_INSTALLER_ARGUMENTS
}

pub type UpdateChanged = Arc<dyn Fn(DesktopUpdateState) + Send + Sync>;
pub type PrepareInstall = Arc<dyn Fn() -> Pin<Box<dyn Future<Output = ()> + Send>> + Send + Sync>;
pub type LaunchInstaller = Arc<dyn Fn(PathBuf) -> Result<(), String> + Send + Sync>;

#[derive(Clone, Debug)]
struct Manifest {
    version: String,
    path: String,
    sha512: String,
}

struct Inner {
    state: DesktopUpdateState,
    server: String,
    generation: u64,
    checking: bool,
    disposed: bool,
    manifest: Option<Manifest>,
    downloaded: Option<PathBuf>,
}

pub struct DesktopUpdates {
    inner: Mutex<Inner>,
    client: reqwest::Client,
    supported: bool,
    changed: UpdateChanged,
    prepare_install: PrepareInstall,
    launch_installer: LaunchInstaller,
    timer_task: Mutex<Option<tauri::async_runtime::JoinHandle<()>>>,
}

fn is_busy(status: &str) -> bool {
    matches!(status, "downloading" | "installing")
}

impl DesktopUpdates {
    pub fn new(
        current_version: &str,
        supported: bool,
        changed: UpdateChanged,
        prepare_install: PrepareInstall,
        launch_installer: LaunchInstaller,
    ) -> Arc<Self> {
        let client = reqwest::Client::builder()
            .timeout(Duration::from_secs(20))
            .redirect(reqwest::redirect::Policy::none())
            .build()
            .expect("build http client");
        let updates = Arc::new(Self {
            inner: Mutex::new(Inner {
                state: DesktopUpdateState::new(current_version, supported),
                server: String::new(),
                generation: 0,
                checking: false,
                disposed: false,
                manifest: None,
                downloaded: None,
            }),
            client,
            supported,
            changed,
            prepare_install,
            launch_installer,
            timer_task: Mutex::new(None),
        });
        let weak = Arc::downgrade(&updates);
        let task = tauri::async_runtime::handle().spawn(async move {
            let mut interval = tokio::time::interval(UPDATE_INTERVAL);
            interval.tick().await;
            loop {
                interval.tick().await;
                let Some(updates) = weak.upgrade() else {
                    break;
                };
                updates.check().await;
            }
        });
        *updates.timer_task.lock().unwrap() = Some(task);
        updates
    }

    pub fn snapshot(&self) -> DesktopUpdateState {
        self.inner.lock().unwrap().state.clone()
    }

    pub fn busy(&self) -> bool {
        is_busy(&self.inner.lock().unwrap().state.status)
    }

    pub fn set_server(self: &Arc<Self>, server: Option<&str>) -> Result<(), String> {
        let origin = match server {
            Some(value) => server_url(value)?,
            None => String::new(),
        };
        let (snapshot, should_check) = {
            let mut inner = self.inner.lock().unwrap();
            if is_busy(&inner.state.status) {
                return Err("正在更新，请完成后再解绑设备".to_string());
            }
            if origin == inner.server {
                return Ok(());
            }
            inner.server = origin.clone();
            inner.generation += 1;
            inner.manifest = None;
            inner.downloaded = None;
            let current = inner.state.current_version.clone();
            let mut state = DesktopUpdateState::new(&current, self.supported);
            state.message = if !self.supported {
                if cfg!(target_os = "windows") {
                    "开发环境不安装更新，请使用 Windows 安装版。".to_string()
                } else {
                    "当前平台暂不支持自动更新，请重新下载安装包覆盖安装。".to_string()
                }
            } else if !origin.is_empty() {
                "等待检查更新。".to_string()
            } else {
                "配对服务器后，每分钟自动检查更新。".to_string()
            };
            inner.state = state.clone();
            (state, !origin.is_empty())
        };
        (self.changed)(snapshot);
        if should_check {
            let updates = self.clone();
            tauri::async_runtime::spawn(async move {
                updates.check().await;
            });
        }
        Ok(())
    }

    /// 检查版本，失败保留现有可安装版本，不下载文件。
    pub async fn check(self: &Arc<Self>) {
        loop {
            let (server, generation, previous_latest) = {
                let mut inner = self.inner.lock().unwrap();
                if inner.disposed
                    || !self.supported
                    || inner.server.is_empty()
                    || inner.checking
                    || is_busy(&inner.state.status)
                    || inner.state.status == "ready"
                {
                    return;
                }
                inner.checking = true;
                inner.state.status = "checking".to_string();
                inner.state.message = "正在检查新版本…".to_string();
                let snapshot = inner.state.clone();
                let values = (
                    inner.server.clone(),
                    inner.generation,
                    snapshot.latest_version.clone(),
                );
                drop(inner);
                (self.changed)(snapshot);
                values
            };

            let result = self.fetch_manifest(&server).await;
            let mut recheck = false;
            let snapshot = {
                let mut inner = self.inner.lock().unwrap();
                if inner.generation == generation && !inner.disposed {
                    match result {
                        Ok(Some(manifest)) => {
                            inner.state.status = "available".to_string();
                            inner.state.latest_version = Some(manifest.version.clone());
                            inner.state.percent = None;
                            inner.state.last_checked_at = Some(now_ms());
                            inner.state.message =
                                "新版本已发布，点击后才会下载和安装。".to_string();
                            inner.manifest = Some(manifest);
                        }
                        Ok(None) => {
                            inner.state.status = "idle".to_string();
                            inner.state.latest_version = None;
                            inner.state.percent = None;
                            inner.state.last_checked_at = Some(now_ms());
                            inner.state.message = "当前已是最新版本，每分钟自动检查。".to_string();
                            inner.manifest = None;
                        }
                        Err(_) => {
                            inner.state.status = "error".to_string();
                            inner.state.latest_version = previous_latest;
                            inner.state.message =
                                "检查更新失败，请检查网络或联系管理员发布安装包。".to_string();
                        }
                    }
                }
                inner.checking = false;
                if !inner.disposed && inner.generation != generation {
                    recheck = true;
                }
                inner.state.clone()
            };
            (self.changed)(snapshot);
            if !recheck {
                break;
            }
        }
    }

    async fn fetch_manifest(&self, server: &str) -> Result<Option<Manifest>, String> {
        let url = format!(
            "{}/api/devices/updates/latest.yml",
            server.trim_end_matches('/')
        );
        let response = self
            .client
            .get(url)
            .send()
            .await
            .map_err(|_| "check failed".to_string())?;
        if !response.status().is_success() {
            return Err("check failed".to_string());
        }
        let text = response
            .text()
            .await
            .map_err(|_| "check failed".to_string())?;
        let value: Value = serde_json::from_str(&text).map_err(|_| "check failed".to_string())?;
        let version = value
            .get("version")
            .and_then(Value::as_str)
            .ok_or_else(|| "check failed".to_string())?
            .to_string();
        let path = value
            .get("path")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or_else(|| {
                value
                    .get("files")
                    .and_then(Value::as_array)
                    .and_then(|items| items.first())
                    .and_then(|item| item.get("url"))
                    .and_then(Value::as_str)
                    .map(str::to_string)
            })
            .ok_or_else(|| "check failed".to_string())?;
        let sha512 = value
            .get("sha512")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or_else(|| {
                value
                    .get("files")
                    .and_then(Value::as_array)
                    .and_then(|items| items.first())
                    .and_then(|item| item.get("sha512"))
                    .and_then(Value::as_str)
                    .map(str::to_string)
            })
            .ok_or_else(|| "check failed".to_string())?;
        let current = {
            let inner = self.inner.lock().unwrap();
            inner.state.current_version.clone()
        };
        let current_version = Version::parse(&current).map_err(|_| "check failed".to_string())?;
        let latest_version = Version::parse(&version).map_err(|_| "check failed".to_string())?;
        if latest_version > current_version {
            Ok(Some(Manifest {
                version,
                path,
                sha512,
            }))
        } else {
            Ok(None)
        }
    }

    /// 用户主动点击后只下载并校验更新，等待第二次明确点击安装。
    pub async fn download(self: &Arc<Self>) {
        let (server, manifest) = {
            let mut inner = self.inner.lock().unwrap();
            if inner.disposed || is_busy(&inner.state.status) || inner.checking {
                return;
            }
            if inner.state.status != "available" {
                return;
            }
            let Some(manifest) = inner.manifest.clone() else {
                return;
            };
            inner.state.status = "downloading".to_string();
            inner.state.percent = Some(0);
            inner.state.message = "正在下载更新，完成后会提示你确认安装。".to_string();
            let snapshot = inner.state.clone();
            let values = (inner.server.clone(), manifest);
            drop(inner);
            (self.changed)(snapshot);
            values
        };

        match self.download_and_verify(&server, &manifest).await {
            Ok(path) => {
                if self.inner.lock().unwrap().disposed {
                    return;
                }
                let snapshot = {
                    let mut inner = self.inner.lock().unwrap();
                    inner.downloaded = Some(path);
                    inner.state.status = "ready".to_string();
                    inner.state.percent = Some(100);
                    inner.state.message =
                        "更新已下载，点击“安装并重启”后自动安装并重启。".to_string();
                    inner.state.clone()
                };
                (self.changed)(snapshot);
            }
            Err(_) => {
                let snapshot = {
                    let mut inner = self.inner.lock().unwrap();
                    if inner.disposed {
                        return;
                    }
                    inner.downloaded = None;
                    inner.state.status = "error".to_string();
                    inner.state.percent = None;
                    inner.state.message =
                        "更新下载失败，请重新检查后重试。助手不会在退出时自动安装。".to_string();
                    inner.state.clone()
                };
                (self.changed)(snapshot);
            }
        }
    }

    /// 用户完成下载后再次点击，停止本机任务并启动安装程序。
    pub async fn install(self: &Arc<Self>) {
        let path = {
            let mut inner = self.inner.lock().unwrap();
            if inner.disposed || is_busy(&inner.state.status) || inner.checking {
                return;
            }
            if inner.state.status != "ready" {
                return;
            }
            let Some(path) = inner.downloaded.take() else {
                return;
            };
            inner.state.status = "installing".to_string();
            inner.state.percent = Some(100);
            inner.state.message = "正在停止本机任务并安装更新…".to_string();
            let snapshot = inner.state.clone();
            drop(inner);
            (self.changed)(snapshot);
            path
        };
        (self.prepare_install)().await;
        if self.inner.lock().unwrap().disposed {
            return;
        }
        if let Err(error) = (self.launch_installer)(path.clone()) {
            let snapshot = {
                let mut inner = self.inner.lock().unwrap();
                if inner.disposed {
                    return;
                }
                inner.downloaded = Some(path);
                inner.state.status = "ready".to_string();
                inner.state.percent = Some(100);
                inner.state.message =
                    format!("安装程序启动失败：{error}。请重试或手动运行下载的安装包。");
                inner.state.clone()
            };
            (self.changed)(snapshot);
        }
    }

    async fn download_and_verify(
        &self,
        server: &str,
        manifest: &Manifest,
    ) -> Result<PathBuf, String> {
        let url = format!(
            "{}/api/devices/updates/{}",
            server.trim_end_matches('/'),
            manifest.path.trim_start_matches('/')
        );
        let response = self
            .client
            .get(url)
            .send()
            .await
            .map_err(|_| "download failed".to_string())?;
        if !response.status().is_success() {
            return Err("download failed".to_string());
        }
        let total = response.content_length().unwrap_or(0);
        let target = std::env::temp_dir().join(format!("deepclaw-update-{}.exe", manifest.version));
        let _ = tokio::fs::remove_file(&target).await;
        let mut file = tokio::fs::File::create(&target)
            .await
            .map_err(|_| "download failed".to_string())?;
        let mut hasher = Sha512::new();
        let mut downloaded: u64 = 0;
        let mut last_percent: Option<u32> = None;
        let mut stream = response.bytes_stream();
        while let Some(chunk) = stream.next().await {
            let chunk = chunk.map_err(|_| "download failed".to_string())?;
            file.write_all(&chunk)
                .await
                .map_err(|_| "download failed".to_string())?;
            hasher.update(&chunk);
            downloaded += chunk.len() as u64;
            if total > 0 {
                let percent = ((downloaded as f64 / total as f64) * 100.0).round() as u32;
                let percent = percent.min(100);
                if last_percent != Some(percent) {
                    last_percent = Some(percent);
                    let snapshot = {
                        let mut inner = self.inner.lock().unwrap();
                        if inner.disposed {
                            return Err("disposed".to_string());
                        }
                        if inner.state.status == "downloading" {
                            inner.state.percent = Some(percent);
                            Some(inner.state.clone())
                        } else {
                            None
                        }
                    };
                    if let Some(snapshot) = snapshot {
                        (self.changed)(snapshot);
                    }
                }
            }
        }
        file.flush()
            .await
            .map_err(|_| "download failed".to_string())?;
        drop(file);
        let digest = BASE64.encode(hasher.finalize());
        if digest != manifest.sha512 {
            let _ = tokio::fs::remove_file(&target).await;
            return Err("checksum mismatch".to_string());
        }
        Ok(target)
    }

    pub fn dispose(&self) {
        {
            let mut inner = self.inner.lock().unwrap();
            inner.disposed = true;
        }
        if let Some(task) = self.timer_task.lock().unwrap().take() {
            task.abort();
        }
    }
}
