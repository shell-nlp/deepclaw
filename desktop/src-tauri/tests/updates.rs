use std::future::Future;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::pin::Pin;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use base64::Engine;
use serde_json::json;
use sha2::{Digest, Sha512};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::Semaphore;
use tokio::task::JoinHandle;

use deepclaw_desktop_lib::protocol::DesktopUpdateState;
use deepclaw_desktop_lib::updates::{
    windows_installer_arguments, DesktopUpdates, LaunchInstaller, PrepareInstall, UpdateChanged,
    UPDATE_INTERVAL,
};

async fn wait_until<F: FnMut() -> bool>(mut check: F) {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(10);
    while !check() {
        if tokio::time::Instant::now() >= deadline {
            panic!("等待状态超时");
        }
        tokio::time::sleep(Duration::from_millis(15)).await;
    }
}

fn sha512_base64(bytes: &[u8]) -> String {
    base64::engine::general_purpose::STANDARD.encode(Sha512::digest(bytes))
}

#[test]
fn automatic_update_interval_is_one_minute() {
    assert_eq!(UPDATE_INTERVAL, Duration::from_secs(60));
}

#[test]
fn installer_arguments_use_silent_update_without_installer_restart_race() {
    let args = windows_installer_arguments();
    assert!(args.contains(&"/S"));
    assert!(!args.contains(&"/R"));
    assert!(args.contains(&"/UPDATE"));
}

fn manifest_json(version: &str, filename: &str, bytes: &[u8]) -> String {
    json!({
        "version": version,
        "path": filename,
        "sha512": sha512_base64(bytes),
        "files": [{
            "url": filename,
            "sha512": sha512_base64(bytes),
            "size": bytes.len(),
        }],
    })
    .to_string()
}

struct MockConfig {
    manifest: Option<String>,
    manifest_gate: Option<Arc<Semaphore>>,
    download: Option<Vec<u8>>,
    download_gate: Option<Arc<Semaphore>>,
}

struct MockServer {
    addr: SocketAddr,
    requests: Arc<Mutex<Vec<String>>>,
    config: Arc<Mutex<MockConfig>>,
    handle: JoinHandle<()>,
}

impl MockServer {
    async fn start(manifest: Option<String>, download: Option<Vec<u8>>) -> MockServer {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();
        let requests = Arc::new(Mutex::new(Vec::new()));
        let config = Arc::new(Mutex::new(MockConfig {
            manifest,
            manifest_gate: None,
            download,
            download_gate: None,
        }));
        let handle = {
            let requests = requests.clone();
            let config = config.clone();
            tokio::spawn(async move {
                loop {
                    let Ok((mut socket, _)) = listener.accept().await else {
                        break;
                    };
                    let requests = requests.clone();
                    let config = config.clone();
                    tokio::spawn(async move {
                        let _ = handle_http(&mut socket, requests, config).await;
                    });
                }
            })
        };
        MockServer {
            addr,
            requests,
            config,
            handle,
        }
    }

    fn url(&self) -> String {
        format!("http://{}", self.addr)
    }

    fn set_manifest(&self, manifest: Option<String>) {
        self.config.lock().unwrap().manifest = manifest;
    }

    fn set_download(&self, download: Option<Vec<u8>>) {
        self.config.lock().unwrap().download = download;
    }

    fn gate_manifest(&self) -> Arc<Semaphore> {
        let gate = Arc::new(Semaphore::new(0));
        self.config.lock().unwrap().manifest_gate = Some(gate.clone());
        gate
    }

    fn gate_download(&self) -> Arc<Semaphore> {
        let gate = Arc::new(Semaphore::new(0));
        self.config.lock().unwrap().download_gate = Some(gate.clone());
        gate
    }

    fn request_paths(&self) -> Vec<String> {
        self.requests.lock().unwrap().clone()
    }

    fn abort(&self) {
        self.handle.abort();
    }
}

async fn handle_http(
    socket: &mut TcpStream,
    requests: Arc<Mutex<Vec<String>>>,
    config: Arc<Mutex<MockConfig>>,
) -> std::io::Result<()> {
    let mut buffer = Vec::new();
    let mut chunk = [0u8; 1024];
    loop {
        let read = socket.read(&mut chunk).await?;
        if read == 0 {
            break;
        }
        buffer.extend_from_slice(&chunk[..read]);
        if buffer
            .windows(4)
            .any(|window| window == b"\r\n\r\n".as_slice())
            || buffer.len() > 65536
        {
            break;
        }
    }
    let text = String::from_utf8_lossy(&buffer);
    let path = text
        .lines()
        .next()
        .and_then(|line| line.split_whitespace().nth(1))
        .unwrap_or("")
        .to_string();
    requests.lock().unwrap().push(path.clone());
    let (body, gate): (Option<Vec<u8>>, Option<Arc<Semaphore>>) = {
        let guard = config.lock().unwrap();
        if path == "/api/devices/updates/latest.yml" {
            (
                guard.manifest.clone().map(String::into_bytes),
                guard.manifest_gate.clone(),
            )
        } else if path.starts_with("/api/devices/updates/") {
            (guard.download.clone(), guard.download_gate.clone())
        } else {
            (None, None)
        }
    };
    let _permit = match gate {
        Some(gate) => Some(gate.acquire_owned().await.ok()),
        None => None,
    };
    match body {
        Some(body) => {
            let header = format!(
                "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n",
                body.len()
            );
            socket.write_all(header.as_bytes()).await?;
            socket.write_all(&body).await?;
        }
        None => {
            socket
                .write_all(
                    b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                )
                .await?;
        }
    }
    socket.flush().await?;
    let _ = socket.shutdown().await;
    Ok(())
}

struct UpdatesFixture {
    updates: Arc<DesktopUpdates>,
    states: Arc<Mutex<Vec<DesktopUpdateState>>>,
    sequence: Arc<Mutex<Vec<&'static str>>>,
    installed: Arc<Mutex<Vec<PathBuf>>>,
    launches: Arc<AtomicUsize>,
}

impl UpdatesFixture {
    fn new(current: &str, supported: bool) -> UpdatesFixture {
        let states: Arc<Mutex<Vec<DesktopUpdateState>>> = Arc::new(Mutex::new(Vec::new()));
        let sequence: Arc<Mutex<Vec<&'static str>>> = Arc::new(Mutex::new(Vec::new()));
        let installed: Arc<Mutex<Vec<PathBuf>>> = Arc::new(Mutex::new(Vec::new()));
        let launches = Arc::new(AtomicUsize::new(0));
        let changed: UpdateChanged = {
            let states = states.clone();
            Arc::new(move |state| states.lock().unwrap().push(state))
        };
        let prepare: PrepareInstall = {
            let sequence = sequence.clone();
            Arc::new(move || {
                let sequence = sequence.clone();
                let future: Pin<Box<dyn Future<Output = ()> + Send>> = Box::pin(async move {
                    sequence.lock().unwrap().push("shutdown");
                });
                future
            })
        };
        let launch: LaunchInstaller = {
            let sequence = sequence.clone();
            let installed = installed.clone();
            let launches = launches.clone();
            Arc::new(move |path: PathBuf| -> Result<(), String> {
                sequence.lock().unwrap().push("install");
                launches.fetch_add(1, Ordering::SeqCst);
                installed.lock().unwrap().push(path);
                Ok(())
            })
        };
        let updates = DesktopUpdates::new(current, supported, changed, prepare, launch);
        UpdatesFixture {
            updates,
            states,
            sequence,
            installed,
            launches,
        }
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn check_reports_available_without_downloading() {
    let bytes = b"installer-bytes-0.1.3".to_vec();
    let filename = "DeepClaw-Setup-x64-0.1.3.exe";
    let server = MockServer::start(
        Some(manifest_json("0.1.3", filename, &bytes)),
        Some(bytes.clone()),
    )
    .await;
    let fixture = UpdatesFixture::new("0.1.2", true);
    fixture.updates.set_server(Some(&server.url())).unwrap();
    wait_until(|| fixture.updates.snapshot().status == "available").await;
    let snapshot = fixture.updates.snapshot();
    assert_eq!(snapshot.latest_version.as_deref(), Some("0.1.3"));
    assert_eq!(snapshot.current_version, "0.1.2");
    assert!(snapshot.last_checked_at.is_some());
    assert_eq!(
        server.request_paths(),
        vec!["/api/devices/updates/latest.yml".to_string()]
    );
    assert!(!fixture.updates.busy());
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);
    assert!(fixture.sequence.lock().unwrap().is_empty());

    fixture.updates.check().await;
    assert_eq!(fixture.updates.snapshot().status, "available");
    assert_eq!(
        server.request_paths(),
        vec![
            "/api/devices/updates/latest.yml".to_string(),
            "/api/devices/updates/latest.yml".to_string(),
        ]
    );
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);

    server.set_manifest(Some(manifest_json("0.1.2", filename, &bytes)));
    fixture.updates.check().await;
    let snapshot = fixture.updates.snapshot();
    assert_eq!(snapshot.status, "idle");
    assert_eq!(snapshot.latest_version, None);
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);

    fixture.updates.dispose();
    server.abort();
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn download_waits_for_install_confirmation_then_runs_shutdown_and_install() {
    let bytes = b"installer-bytes-0.1.3".to_vec();
    let filename = "DeepClaw-Setup-x64-0.1.3.exe";
    let server = MockServer::start(
        Some(manifest_json("0.1.3", filename, &bytes)),
        Some(bytes.clone()),
    )
    .await;
    let fixture = UpdatesFixture::new("0.1.2", true);
    fixture.updates.set_server(Some(&server.url())).unwrap();
    wait_until(|| fixture.updates.snapshot().status == "available").await;
    let gate = server.gate_download();
    let installer = fixture.updates.clone();
    let task = tokio::spawn(async move {
        installer.download().await;
    });
    wait_until(|| {
        server
            .request_paths()
            .iter()
            .any(|path| path.ends_with(filename))
    })
    .await;
    assert!(fixture.updates.busy());
    assert!(fixture
        .updates
        .set_server(None)
        .unwrap_err()
        .contains("正在更新"));
    fixture.updates.download().await;

    gate.add_permits(1);
    task.await.unwrap();
    assert_eq!(fixture.updates.snapshot().status, "ready");
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);
    assert!(fixture.sequence.lock().unwrap().is_empty());
    let installed = fixture.installed.lock().unwrap().clone();
    assert!(installed.is_empty());
    let downloaded = std::env::temp_dir().join("deepclaw-update-0.1.3.exe");
    assert_eq!(std::fs::read(&downloaded).unwrap(), bytes);
    fixture.updates.check().await;
    assert_eq!(fixture.updates.snapshot().status, "ready");
    fixture.updates.install().await;
    assert_eq!(
        *fixture.sequence.lock().unwrap(),
        vec!["shutdown", "install"]
    );
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 1);
    let installed = fixture.installed.lock().unwrap().clone();
    assert_eq!(installed.len(), 1);
    assert_eq!(
        installed[0].file_name().unwrap().to_string_lossy(),
        "deepclaw-update-0.1.3.exe"
    );
    assert_eq!(std::fs::read(&installed[0]).unwrap(), bytes);
    let states = fixture.states.lock().unwrap().clone();
    assert!(states
        .iter()
        .any(|state| state.status == "downloading" && state.percent == Some(0)));
    assert!(states
        .iter()
        .any(|state| state.status == "ready" && state.percent == Some(100)));
    assert!(states
        .iter()
        .any(|state| state.status == "installing" && state.percent == Some(100)));
    assert_eq!(
        server
            .request_paths()
            .iter()
            .filter(|path| path.ends_with(filename))
            .count(),
        1
    );

    let _ = std::fs::remove_file(&installed[0]);
    fixture.updates.dispose();
    server.abort();
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn download_failure_keeps_tasks_and_allows_retry() {
    let bytes = b"installer-bytes-0.1.4".to_vec();
    let filename = "DeepClaw-Setup-x64-0.1.4.exe";
    let server = MockServer::start(Some(manifest_json("0.1.4", filename, &bytes)), None).await;
    let fixture = UpdatesFixture::new("0.1.2", true);
    fixture.updates.set_server(Some(&server.url())).unwrap();
    wait_until(|| fixture.updates.snapshot().status == "available").await;
    fixture.updates.download().await;
    let snapshot = fixture.updates.snapshot();
    assert_eq!(snapshot.status, "error");
    assert!(!snapshot.message.contains("private-path"));
    assert!(!snapshot.message.contains("/api/"));
    assert!(fixture.sequence.lock().unwrap().is_empty());
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);
    assert!(!fixture.updates.busy());

    server.set_download(Some(bytes.clone()));
    fixture.updates.check().await;
    assert_eq!(fixture.updates.snapshot().status, "available");
    fixture.updates.download().await;
    assert_eq!(fixture.updates.snapshot().status, "ready");
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);
    fixture.updates.install().await;
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 1);
    assert_eq!(
        *fixture.sequence.lock().unwrap(),
        vec!["shutdown", "install"]
    );
    let installed = fixture.installed.lock().unwrap().clone();
    assert_eq!(
        installed[0].file_name().unwrap().to_string_lossy(),
        "deepclaw-update-0.1.4.exe"
    );
    let _ = std::fs::remove_file(&installed[0]);

    fixture.updates.dispose();
    server.abort();
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn check_failure_unpaired_generation_and_unsupported() {
    let bytes = b"installer-bytes-0.1.3".to_vec();
    let filename = "DeepClaw-Setup-x64-0.1.3.exe";
    let manifest = manifest_json("0.1.3", filename, &bytes);
    let server = MockServer::start(None, Some(bytes.clone())).await;
    let fixture = UpdatesFixture::new("0.1.2", true);

    fixture.updates.check().await;
    fixture.updates.install().await;
    fixture.updates.download().await;
    assert!(server.request_paths().is_empty());
    assert_eq!(fixture.updates.snapshot().status, "idle");
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);

    fixture.updates.set_server(Some(&server.url())).unwrap();
    wait_until(|| fixture.updates.snapshot().status == "error").await;
    assert!(!fixture.updates.snapshot().message.contains("private-path"));
    assert!(!fixture.updates.snapshot().message.contains("/api/"));
    fixture.updates.install().await;
    fixture.updates.download().await;
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);
    assert!(fixture.sequence.lock().unwrap().is_empty());

    server.set_manifest(Some(manifest));
    let gate = server.gate_manifest();
    fixture.updates.set_server(None).unwrap();
    let before = server.request_paths().len();
    fixture.updates.set_server(Some(&server.url())).unwrap();
    wait_until(|| server.request_paths().len() > before).await;
    assert_eq!(fixture.updates.snapshot().status, "checking");
    fixture.updates.set_server(None).unwrap();
    gate.add_permits(1);
    tokio::time::sleep(Duration::from_millis(150)).await;
    let snapshot = fixture.updates.snapshot();
    assert_eq!(snapshot.status, "idle");
    assert_eq!(snapshot.latest_version, None);
    assert!(!server
        .request_paths()
        .iter()
        .any(|path| path.ends_with(filename)));

    let dev = UpdatesFixture::new("0.1.2", false);
    let requests_before = server.request_paths().len();
    dev.updates.set_server(Some(&server.url())).unwrap();
    dev.updates.check().await;
    dev.updates.install().await;
    tokio::time::sleep(Duration::from_millis(150)).await;
    assert_eq!(dev.updates.snapshot().status, "unsupported");
    assert_eq!(server.request_paths().len(), requests_before);
    assert_eq!(dev.launches.load(Ordering::SeqCst), 0);

    fixture.updates.dispose();
    dev.updates.dispose();
    server.abort();
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn dispose_during_download_skips_install() {
    let bytes = b"installer-bytes-0.1.5".to_vec();
    let filename = "DeepClaw-Setup-x64-0.1.5.exe";
    let server = MockServer::start(
        Some(manifest_json("0.1.5", filename, &bytes)),
        Some(bytes.clone()),
    )
    .await;
    let fixture = UpdatesFixture::new("0.1.2", true);
    fixture.updates.set_server(Some(&server.url())).unwrap();
    wait_until(|| fixture.updates.snapshot().status == "available").await;
    let gate = server.gate_download();
    let installer = fixture.updates.clone();
    let task = tokio::spawn(async move {
        installer.download().await;
    });
    wait_until(|| {
        server
            .request_paths()
            .iter()
            .any(|path| path.ends_with(filename))
    })
    .await;
    fixture.updates.dispose();
    gate.add_permits(1);
    task.await.unwrap();
    assert_eq!(fixture.launches.load(Ordering::SeqCst), 0);
    assert!(fixture.sequence.lock().unwrap().is_empty());
    let target = std::env::temp_dir().join("deepclaw-update-0.1.5.exe");
    let _ = std::fs::remove_file(target);
    server.abort();
}

#[test]
fn new_outside_tokio_runtime_does_not_panic() {
    let fixture = UpdatesFixture::new("0.1.4", true);
    fixture.updates.dispose();
}
