# 客户端设备执行

## 结构与权限

```mermaid
flowchart LR
  W[网页：我的设备与聊天选择器] -->|登录用户令牌| A[FastAPI 设备 API]
  G[服务端通用智能体] -->|动态设备工具| M[设备中间件]
  M --> Q[(共享数据库：任务与输出)]
  A --> Q
  D[Tauri 本机助手] -->|设备专用凭据：主动 WSS| A
  D --> S{本机总开关与能力校验}
  S -->|读取| F[授权目录文件工具]
  S -->|请求批准模式：写入或命令| H[本机人工确认]
  S -->|完全访问模式：已开启能力| X
  H --> X[Rust 设备工具执行器]
  X -->|输出与最终状态| D
```

桌面端使用 Tauri v2 + Rust 与 TypeScript，复用现有 Python 服务端。网页不能打开本机授权；配对、客户端启动与重连均默认关闭。服务端从登录身份覆盖 `state.user_id`，设备归属按用户隔离，管理员也不能操作他人的设备。

网页聊天显式发送 `state.device_id`：空值禁用本轮设备工具，非空只允许该设备。IM 未传该字段时可使用当前用户已开启的设备。模型调用时才注入在线、开启设备的名称、目录与能力；关闭后不再注入新信息，但已经进入聊天历史的内容不会被追溯删除。

桌面配对时填写能直接访问 `/api/devices/*` 的服务端地址。开发环境可直接填后端地址（例如 `http://127.0.0.1:7869`）；如果填前端地址，则该地址必须把 `/api/devices/*` 的 HTTP、WebSocket 及更新清单完整反代到 FastAPI。配对领取接口是公开的一次性高熵配对码入口，不能要求桌面客户端预先登录。

设备向模型提供最多 7 个统一带 `device_` 前缀的工具：`device_read`、`device_write`、`device_edit`、`device_shell`、`device_grep`、`device_find`、`device_ls`。`device_edit` 使用基于原文件的唯一、非重叠 `old_text/new_text` 精确替换；`device_grep` 和 `device_find` 遵守 `.gitignore`；`device_shell` 是一个工具入口，内部按设备平台和显式选择切换 Bash 或 PowerShell。服务端只注入设备当前启用的工具；客户端提供轻量 4 个（`read`、`write`、`edit`、`shell`）与全量 7 个快捷预设，默认全量。轻量适合日常编码和小项目，全量更适合大型代码库及需要搜索、查找和目录浏览的任务；旧版三个能力组只做兼容。

`device_read` 同时支持文本分段读取和 PNG/JPEG/GIF/WebP/BMP 图片。图片按文件头识别，单图不超过 1 MB；设备结果先进入 `ToolMessage.artifact`，下一次模型调用再转换为带 `image_url` 的图片内容块，网页设备任务接口只展示脱敏摘要，不重复下发完整 base64。

## 一次操作的生命周期

网页设备管理与本机授权台（界面验证使用示例数据）：

![网页设备管理](../assets/img/devices-web.png)

![本机授权与审批](../assets/img/devices-desktop.png)

```mermaid
sequenceDiagram
  participant U as 用户
  participant A as 智能体
  participant S as 共享任务队列
  participant D as 本机助手
  U->>D: 配对、选择目录、打开开关
  D->>S: 上报单调版本权限
  A->>S: 校验归属、在线、能力，持久化任务
  S->>D: execute（稳定任务 ID）
  D->>D: 先持久化去重，再校验当前权限
  D->>U: 写入或命令：展示完整参数
  U->>D: 批准或拒绝
  D->>S: 有序事件、输出和最终结果
  S->>A: 工具结果
```

服务端用用户、设备、会话、工具调用 ID 派生稳定任务 ID；本机 SQLite 在执行前登记任务。重复投递不重新执行，事件用序号确认重传。客户端重启前仍运行的任务标记为 `uncertain`，等待人工核对，禁止自动重跑。取消先于执行消息到达时也登记取消记录。

文件读取与搜索在授权目录内自动执行；修改、精确编辑和命令是否逐次询问，由本机「操作审批」决定：

| 模式 | 读取与搜索 | 写入与编辑 | 运行命令 |
| --- | --- | --- | --- |
| 请求批准（默认） | 自动执行 | 本机逐次批准 | 本机逐次批准 |
| 完全访问权限 | 自动执行 | 自动执行 | 自动执行 |

两档都要求总开关开启、对应能力开启且授权版本有效。文件工具仍校验真实目录，命令工作目录仍需在授权目录内；命令具有当前账户权限，可能访问目录外文件或网络，工作目录不是沙箱。模式偏好只保存在本机，网页和服务端不能替用户切换。重启保留模式偏好，但总开关始终关闭；旧配置及未知模式回退为请求批准。

改变模式、目录、能力或总开关会取消旧版本任务，切换为完全访问不会批准之前等待中的任务。自动执行任务先持久化 `queued` 事件，再按到达顺序串行执行，不弹人工审批提示；执行记录保留自动执行标记，并可停止排队或运行中的任务。取消运行中进程后，等待进程退出才报告取消；取消不能撤销已经发生的文件或外部系统修改。

文件工具校验真实路径，拒绝路径穿越和指向目录外的链接。目录校验不是抵御本机恶意进程并发替换路径的操作系统隔离机制。`device_shell` 只接受 `auto`、`bash`、`powershell` 三种模式，由本机固定适配器查找并启动对应 Shell，不接受模型传入任意可执行文件或 Shell 路径；`auto` 在 Windows 优先 PowerShell，其他平台使用 Bash。命令限制工作目录、超时和输出，但进程拥有当前账户权限，不能宣称命令只能访问授权目录；需要更强隔离时应再接操作系统沙箱。

## 服务端部署

### 下载安装

网页「我的设备」按服务器已发布的安装包提供「下载 Windows 本机助手」与「下载 Linux 本机助手」按钮。下载后运行安装包，打开本机助手，再在网页点击「连接新设备」生成配对码；在助手中输入当前服务器地址和配对码，选择目录后开启访问。Windows 分发固定文件 `DeepClaw-Setup-x64.exe`，Linux 分发固定文件 `DeepClaw-linux-x64.AppImage`。

在 `desktop` 目录执行 `pnpm package:win` 会通过 Tauri 构建在 `src-tauri/target/release/bundle/nsis/` 生成 NSIS 安装包，由发布脚本复制/重命名为 `release/DeepClaw-Setup-x64-<版本>.exe`，并自动发布至仓库的 `.deepclaw/downloads/DeepClaw-Setup-x64.exe`。已有安装包可执行 `node scripts/publish-installer.mjs` 单独发布。安装包为构建产物，不进入 Git。

Linux 环境安装 `libwebkit2gtk-4.1-dev`、`libgtk-3-dev`、`libayatana-appindicator3-dev`、`librsvg2-dev`、`libssl-dev`、`pkg-config`、`build-essential` 后执行 `pnpm package:linux`，会在 `src-tauri/target/release/bundle/deb/` 与 `src-tauri/target/release/bundle/appimage/` 生成 `.deb` 和 `.AppImage`，并由 `scripts/publish-linux.mjs` 把 AppImage 复制/发布为 `.deepclaw/downloads/DeepClaw-linux-x64.AppImage`；已有 AppImage 可执行 `node scripts/publish-linux.mjs` 单独发布。设备令牌由 Secret Service（GNOME Keyring / KWallet）保存。

服务端公开 `GET /api/devices/installer` 查询发布状态（含 Windows 与 Linux 发布状态），`GET /api/devices/installer/windows-x64` 与 `GET /api/devices/installer/linux-x64` 下载对应附件（支持范围请求）。仅分发固定文件，不接受路径参数；下载无需登录，设备配对仍需登录。缺包或空文件时网页显示暂未发布并提供重新检查。

Docker 镜像不内置安装包。部署时将安装包目录只读挂载至 `/deepclaw/.deepclaw/downloads`，Windows 文件名必须为 `DeepClaw-Setup-x64.exe`，Linux 文件名必须为 `DeepClaw-linux-x64.AppImage`；多实例使用相同发布文件，例如 Compose 服务配置：

```yaml
volumes:
  - ./desktop-downloads:/deepclaw/.deepclaw/downloads:ro
```

将构建生成的 `.deepclaw/downloads` 整体复制到宿主机 `desktop-downloads`，包含固定下载安装包与 `updates/` 下的版本文件、`latest.yml`（blockmap 若存在则一并包含）；确保容器用户可读。发布时先传版本文件，最后原子替换清单，防止客户端读到半成品。无需为安装包分发执行数据库迁移。

### 用户主动更新

Windows 安装版通过 Rust 更新模块连接已配对服务器的 `/api/devices/updates/`。配对后立即检查，之后每分钟检查一次；断线时仍使用已保存的服务器检查，解绑后停止检查。Windows 启动时使用独立的 WebView2 数据目录，避免更新或重启期间旧缓存锁影响窗口创建。新版本分两步交付：用户先点击「下载更新」，下载和 SHA-512 校验完成后状态变为 `ready` 并提示安装；用户再点击「安装并重启」，客户端才停止本机任务；更新辅助脚本等待应用退出后，以 `/S /UPDATE` 静默运行 NSIS 安装程序，并在安装完成后自动重启。系统通知只提示状态，不自动下载或安装。

只有用户点击「下载更新」才下载；禁止后台自动下载、降级，以及退出时自动安装。下载期间展示进度，客户端按清单 SHA-512 校验完整性；校验通过后仍等待用户点击「安装并重启」，此时才停止本机任务、关闭访问、静默安装并自动重启。检查或下载失败展示可重试错误，不暴露内部路径或错误堆栈。完全退出发生在下载期间时不继续触发安装。

服务器只公开 `latest.yml` 和匹配 `DeepClaw-Setup-x64-<版本>.exe[.blockmap]` 的受控文件，支持范围读取。发布器禁止不同内容覆盖同一版本，多实例需同步同一目录。此更新通道没有新增数据库字段或迁移；生产发布仍应配置企业代码签名，并使用 HTTPS。Linux 版本当前不启用该 Windows 安装包更新通道，更新面板会提示通过重新下载安装包或包管理器更新。

| 项目 | 当前实现 |
| --- | --- |
| 数据库 | 配置 PostgreSQL 类型的 `DATABASE_URL` 时共享 PostgreSQL；未配置时统一使用本地 SQLite `.deepclaw/deepclaw.db` |
| 任务路由 | 数据库队列，每连接约 1 秒轮询；暂不依赖 Redis |
| 连接 | 数据库原子连接租约，同一设备只接收一个活动连接；心跳与连接标识防止旧连接覆盖 |
| 凭据 | 五分钟高熵单次配对码；设备专用令牌，服务端只存散列；Windows 由 DPAPI 加密保存，Linux 由系统 Secret Service 保存 |
| 本机权限 | 总开关默认关闭；7 个工具独立开关，默认全量并支持轻量 4 个预设；操作审批在本机选择请求批准或完全访问权限 |
| 限额 | 任务十分钟过期，命令 1–300 秒；文本读写最大 256 KB，输出最大 128 KB，目录最多返回 1000 项 |
| 历史 | 界面展示最近 50 项；任务去重记录保留，不提供自动清理，需按部署数据策略管理 |

正式多实例部署需要共享 PG，反向代理放行 WSS 和认证头并设置大于心跳周期的空闲超时。客户端主动连接公网服务器，电脑无需开放端口。当前轮询实现适合首版落地，大规模设备数应压测数据库连接与轮询开销，再引入消息代理。

新增 `devices`、`device_pairings`、`device_tasks` 三张独立表，首次访问设备功能时创建，不改已有用户、会话或渠道表。上线前备份元数据库并在预发布验证建表权限；本次开发测试只操作临时数据库。回退时先关闭本机授权和客户端，再回退服务与前端，保留设备表用于审计，不自动删表。

网页解绑撤销服务端凭据，连接监管器随后断开设备，本机停止任务；断网时由本机连接失效处理。桌面「解绑」关闭访问并移除本地凭据，服务端设备仍可从网页撤销。正式分发还需企业代码签名；当前不含远程桌面、屏幕采集、任意二进制传输或浏览器扩展。

## 验证

本轮验证记录（2026-11-02）：两档审批与更新功能的桌面 15 项测试、设备及安装包后端 11 项并行测试通过；网页 54 项测试、Lint、生产构建及 Ruff 通过。Windows 0.1.2 安装包与清单已生成，实际文件大小、SHA-512、网页下载别名和 HTTP 范围读取均已核对。隔离 Electron 使用真实更新库验证了检查时不下载安装包、主动触发后校验下载并先停止任务，再调用安装入口（安装入口替身，未执行真实安装）。隔离界面预览验证了两档授权、新版本提示和下载进度；未重启或部署服务器，未操作已安装助手。

```powershell
uv run ruff check .
uv run pytest tests/test_devices.py -q -n auto
cd frontend
node --test "tests/*.test.mjs"
pnpm lint
pnpm build
cd ../desktop
pnpm build
pnpm test
```

后端验证单次配对、多用户隔离、授权版本、连接租约、真实 WebSocket 和真实 Agent 动态工具路由；桌面测试使用临时目录、SQLite、真实子进程和回环 WebSocket，覆盖路径越界、审批去重、取消、超时和断线关闭。

本次验证记录（2026-10-30）：

- Ruff、网页类型检查和生产构建通过，静态导出已更新；网页 52 项测试通过，桌面 4 项集成测试通过。
- 设备、应用装配和启动测试共 15 项并行通过，包含开启延迟工具搜索的真实 Agent 图调用。启动测试原先意外使用运行配置里的共享 PG，引发并行锁竞争；已将这些测试的 RunStore 改为内存隔离。
- 后端较大范围回归排除会连接共享 Neo4j 的 `test_graph_db.py`，结果 335 项通过、2 项存量失败：`test_general_agent_common.py` 仍断言不存在的 `get_agent_tools()`，并断言通用中间件没有代码中已有的天气审批中间件；本次未修改这些业务行为。
- 真实 Electron + 独立 FastAPI + 临时 SQLite 验证配对、默认关闭、目录读取、写入批准与拒绝、命令输出，以及关闭总开关停止进程。打包后的 EXE 已真实启动，验证固定 preload 可用、渲染进程没有 Node 权限。网页在 1440px 和 390px 检查无横向溢出。
- Windows NSIS 安装包已生成；未配置代码签名，未执行生产部署。当前构建依赖固定 `app-builder-lib` 使用 `@electron/get` 3.1.0，以兼容打包器实际调用的缓存枚举。
