# DeepClaw 本机助手

Tauri v2 + Rust + React + TypeScript 桌面客户端。智能体仍运行在服务器；本机助手通过主动建立的 WSS 连接接收操作，不需要开放电脑入站端口。

## 运行与打包

需要 Node.js 24、pnpm 和 Rust 工具链。Windows 需要 MSVC 构建工具与 WebView2；Linux 需要 `build-essential`、`pkg-config`、`libwebkit2gtk-4.1-dev`、`libgtk-3-dev`、`libayatana-appindicator3-dev`、`librsvg2-dev`、`libssl-dev` 以及可用的 Secret Service（GNOME Keyring / KWallet，用于保存设备凭据）。首次安装需下载 Tauri CLI、Rust 依赖与前端依赖。

```bash
cd desktop
pnpm install
pnpm dev
```

```bash
pnpm build
pnpm test
pnpm package:dir    # 生成 src-tauri/target/release 下的可执行文件（不打安装包）
pnpm package:win    # Windows：生成 NSIS 安装程序并发布到服务端下载目录
pnpm package:linux  # Linux：生成 deb 与 AppImage 并发布 AppImage
```

安装包默认未签名，正式发布需在企业构建环境配置代码签名。平台打包配置分别在 `src-tauri/tauri.windows.conf.json` 与 `src-tauri/tauri.linux.conf.json` 中。

`pnpm package:win` 先执行 `tauri build`，在 `src-tauri/target/release/bundle/nsis/` 生成安装程序（文件名通常为 `DeepClaw 本机助手_<版本>_x64-setup.exe`），再由 `scripts/publish-installer.mjs` 复制并重命名为 `release/DeepClaw-Setup-x64-<版本>.exe`，随后发布到仓库的 `.deepclaw/downloads/DeepClaw-Setup-x64.exe`，网页「我的设备」可直接下载。已有安装包可运行 `node scripts/publish-installer.mjs` 单独发布（也兼容以 `release/DeepClaw-Setup-x64-<版本>.exe` 作为来源）；远程或容器部署的文件挂载方式见 [设备执行设计](../docs/local-devices.md#下载安装)。

`pnpm package:linux` 在 Linux 上生成 `src-tauri/target/release/bundle/deb/` 下的 `.deb` 与 `src-tauri/target/release/bundle/appimage/` 下的 `.AppImage`，并把 AppImage 复制为 `release/DeepClaw-linux-x64.AppImage`、发布到 `.deepclaw/downloads/DeepClaw-linux-x64.AppImage`，网页「我的设备」会显示 Linux 下载按钮。`.deb` 可用 `sudo apt install ./<文件名>.deb` 安装，`.AppImage` 需先 `chmod +x` 再运行。Linux 版本使用系统凭据库保存设备令牌，系统托盘需要桌面环境支持 AppIndicator。

## 版本更新

Windows 安装版在配对后立即检查当前服务器，之后每分钟检查一次。发现新版本后，用户先点击「下载更新」；下载和校验完成后再次提示，只有点击「安装并重启」才会关闭本机访问、停止未完成任务，由更新辅助脚本等待应用退出，以 `/S /UPDATE` 静默安装，并在安装完成后自动重启。不点击就不下载、不安装，退出也不会自动安装。下载失败可重新检查后重试。开发模式不执行更新。

Linux 版本当前不启用 Windows 安装包更新通道，更新面板会提示通过重新下载安装包或包管理器更新；配对、本机执行、审批与通知功能正常可用。

发布前同步递增 `package.json` 与 `src-tauri/tauri.conf.json` 的版本并执行 `pnpm package:win`（发布脚本优先读取 `package.json` 版本），脚本会发布版本化 EXE、blockmap（若存在）与 `updates/latest.yml`（包含 SHA-512），最后原子替换清单。不允许用不同安装包覆盖同一版本。服务端需部署整个 `.deepclaw/downloads` 目录并支持范围请求，更新 API 为 `/api/devices/updates/*`。更新源由配对服务器指定。

0.1.0 / 0.1.1 尚无自动更新能力，需要先手动安装 0.1.2 或更新版本一次。

## 使用

1. 登录网页，进入「我的设备」，按系统点击「下载 Windows 本机助手」或「下载 Linux 本机助手」并安装（Linux 也可执行 `pnpm package:linux` 后安装生成的 `.deb`），再点击「连接新设备」。
2. 在本机助手输入服务器根地址、一次性配对码和设备名。
3. 添加授权目录，按需开关 7 个本机工具（默认全量，也可一键切换轻量 4 个），然后打开总开关。
4. 在网页聊天输入区选择这台设备，向智能体提出本机任务。
5. 在「操作审批」选择请求批准或完全访问权限。请求批准是默认模式，写入和命令逐次询问；完全访问自动执行已开启的能力。模式变更会停止未完成任务。

远端服务器必须使用 HTTPS，并支持 `/api/devices/connect` WebSocket 升级。仅回环地址允许 HTTP 开发连接。关闭窗口保留托盘；退出、重启、断线后授权自动关闭，重连不会自动开启。

文件工具受真实路径目录校验限制；**命令以当前操作系统账户权限运行，工作目录不等于系统沙箱**。完全访问仍受总开关、能力开关和文件目录校验约束，命令可能访问目录外文件或网络。模式偏好保存在本机，重启、断线后仍须手动开启总开关。详情见 [设备执行设计](../docs/local-devices.md)。
