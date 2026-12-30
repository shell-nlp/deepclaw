<p align="right">
  <strong>🇨🇳 中文</strong> | <a href="README_EN.md">🇬🇧 English</a>
</p>

<p align="center">
  <img src="assets/img/logo.png" alt="DeepClaw" width="360">
</p>

<p align="center">
  <strong>开箱可用的企业级智能体工作台</strong><br>
  一个 FastAPI 进程同时提供 AG-UI 运行时、知识库、技能、渠道接入与前端界面
</p>

<p align="center">
  <a href="#"><img alt="License" src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square"></a>
  <a href="#"><img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115-009688?style=flat-square&logo=fastapi&logoColor=white"></a>
  <a href="#"><img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-Agent-1C3C3C?style=flat-square"></a>
  <a href="#"><img alt="AG-UI" src="https://img.shields.io/badge/AG--UI-Protocol-4D6BFE?style=flat-square"></a>
  <a href="#"><img alt="Next.js" src="https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white"></a>
  <a href="#"><img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white"></a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a>
  ·
  <a href="#核心能力">核心能力</a>
  ·
  <a href="#界面预览">界面预览</a>
  ·
  <a href="#api-接口">API 接口</a>
  ·
  <a href="#配置说明">配置说明</a>
  ·
  <a href="#项目结构">项目结构</a>
</p>

DeepClaw 把「智能体运行时」和「周边工程」收敛成一个可直接部署的服务：浏览器与 IM 渠道走同一套
AG-UI 运行协议，通用智能体与 RAG 智能体通过同一个 `agentId` 切换，会话状态由 LangGraph
checkpoint 统一持久化，前后端分离部署（前端通过 pnpm 独立启动）。

适合这些场景：

- 需要一套统一入口来承载多个业务智能体（通用助手、知识库问答、后续自定义 Agent）。
- 需要把智能体接入飞书 / 钉钉 / 微信等内部渠道，并支持一个用户维护多条绑定。
- 需要在工具调用前插入人工审批，或让智能体在关键节点向用户追问。
- 需要私有化部署：模型走任意 OpenAI 兼容网关，状态落自己的 PostgreSQL。

## 核心能力

| 能力 | 说明 |
|------|------|
| 统一 AG-UI 运行时 | 浏览器与渠道都调用 `/api/agui/runs`，顶层 `agentId` 选择智能体，SSE 流式返回并支持 `Last-Event-ID` 断线重放 |
| 多智能体自动发现 | 新增智能体只需在 `deepclaw/agents/<name>/agent.py` 定义 `Agent` 子类，注册表自动加载，无需改路由 |
| 会话与状态 | Thread 归属、Run 记录、事件缓存、图状态统一由 LangGraph checkpoint + PostgreSQL 持久化，多实例可共享 |
| 通用 Agent | 基于 LangGraph / DeepAgents 构建，内置天气、网页抓取、检索等工具，支持 MCP 配置与技能包扩展 |
| RAG 知识库 | 知识库创建、文档上传、切片查看、图检索，以及独立的 RAG 智能体问答 |
| 多模态输入 | AG-UI `messages` 支持文本与图片等混合内容块，由适配层转换后交给模型 |
| 人机协作（HITL） | 工具调用前可配置审批，支持批准 / 编辑 / 拒绝；中断通过 `RUN_FINISHED.outcome` 暴露，恢复走标准 `resume[]` |
| 技能管理 | 技能列表、上传与删除，技能包以 zip 形式落到工作区技能目录 |
| 渠道接入 | 内置飞书、钉钉、微信 ClawBot 接入，统一以「绑定（binding）」为多用户边界 |
| 图表工具 | 内置 9 种 matplotlib 图表渲染，可配置公网前缀，生成结果由服务直接对外提供 |
| 定时任务（可选） | `CronMiddleware` 提供 Agent 可调用的定时任务增删查能力，默认 Agent 未启用，需要时显式接入 |
| 认证与账号 | 不透明访问令牌（`sha256` 入库、可即时撤销）与管理员/普通用户角色；支持本地账号与 OIDC 单点登录；所有接口都要求账号密码登录 |
| 使用概览与日志管理 | 管理员可查看在线人数、今日/本月/累计问答量与账号使用明细，并检索结构化日志或原始进程日志 |
| 单点登录（SSO） | OIDC 授权码 + PKCE，Issuer 自动发现端点；提供方在管理界面维护，支持 claim 映射与角色映射，保存即生效 |
| 多执行后端 | 支持 `local_shell`、`store`、`opensandbox`、`cube_sandbox` 四种执行模式 |
| 多用户沙箱隔离 | `opensandbox` 模式下每个用户拥有独立的 OpenSandbox 容器，工作区与会话历史隔离，公共技能/记忆可按配置共享 |
| 前端界面 | Next.js + React 聊天 UI，构建后由 FastAPI 的 `/` 统一托管 |
| 可观测性 | 可选接入 Phoenix tracing 和 Tavily 搜索；会话状态默认本地 SQLite 持久化，多实例可切 PostgreSQL 共享 |

## 界面预览

### 客户端设备

网页「我的设备」可配对多台电脑并查看授权和执行记录。安装 [本机助手](desktop/README.md) 后，在电脑上选择目录并打开开关，聊天中选择设备即可使用本机文件和命令工具。客户端默认启用全量 7 个工具，也可切换为轻量 4 个；本机还可选择「请求批准」或「完全访问权限」：前者对修改与命令逐次询问，后者自动执行已开启能力；退出或断线后自动关闭访问。桌面端使用 Tauri v2 + Rust，支持 Windows 与 Linux，服务端沿用现有 Python。部署和权限边界见 [客户端设备执行](docs/local-devices.md)，实现链路见下文[客户端设备执行架构](#客户端设备执行架构)。

**网页设备管理**：查看在线设备、授权范围与执行记录。

![网页设备管理](assets/img/devices-web.png)

**本机助手**：在电脑上开启访问，选择「请求批准」或「完全访问权限」；助手每小时检查新版本，点击后才下载安装。

![本机助手访问开关、两档授权与版本更新](assets/img/devices-desktop.png)

以下界面覆盖项目的主要工作流：聊天与流式工具调用、人工确认、知识库、技能管理、MCP 管理、
渠道绑定中心与用户管理。截图基于 2026-11-02 的当前界面，使用隔离演示数据；图片位于 `assets/img/`。

### 登录与账号入口

![登录页](assets/img/login.png)

用户名唯一登录；显示名可选，未配置时界面回退显示用户名。邮箱仅作资料展示、不参与登录。公开注册默认关闭，账号由管理员创建；未登录访问会跳转到该页面。

### 聊天主界面

![聊天界面](assets/img/chat.png)

统一承载 Agent 对话、工具调用流式输出和核心交互入口。

### Human in the Loop 人工确认

![Human in the Loop](assets/img/human_in_the_loop.png)

展示工具调用进入人工确认后的审批与参数编辑流程。

### 知识库管理

![知识库管理](assets/img/knowledge_base.png)

用于查看知识库列表、知识详情、文档分页和切片明细。

### 技能管理

![技能管理](assets/img/skill_management.png)

用于上传、删除和维护工作区技能目录。

### MCP 管理

![MCP 管理](assets/img/mcp_management.png)

用于维护服务端全局 MCP 配置和总开关。管理员保存后，所有具备 MCP 使用权限的账号在智能体运行中统一使用，浏览器不再保存服务配置。

### 渠道管理

![渠道管理](assets/img/channels_management.png)

统一的渠道绑定中心：同一用户可维护多条飞书 / 微信绑定，每条绑定独立二维码、独立状态、独立删除。
渠道页同时展示待处理和异常消息，支持补发已有结果、人工核对后结束异常任务；详见 [渠道消息可靠性与恢复](docs/channel-reliability.md)。

### 用户管理

![用户管理](assets/img/user_management.png)

管理员可创建用户、调整角色、启用停用与重置密码；停用或重置密码会即时撤销该用户全部登录令牌。

### 角色管理

![角色管理](assets/img/role_management.png)

角色管理独立成页：左侧是角色清单，右侧按「知识库 / 能力与连接 / 用户管理 / 角色管理 / 模型管理」分组勾选权限，保存后立即生效。

- 内置角色 `admin` / `user` 只读，自定义角色可新建、改名、删除
- 权限项由后端目录统一定义，界面勾选的每一项都对应真实的服务端鉴权规则
- 知识库、技能、渠道、设备接口都按登录账号的角色校验，未登录请求统一返回 `401`
- 还有账号在用的角色不能删除
- 多实例部署时策略变更通过版本号在数秒内同步到所有进程

### 使用概览

管理员可查看当前在线账号、今日 / 本月 / 累计问答量，并按账号查看使用量明细。在线人数按浏览器标签页心跳去重，页面可见时每 45 秒续期，超过 2 分钟未续期自动离线；问答使用量在每次发起新 Run 时记录。

### 日志管理

结构化日志支持按时间范围、级别、业务模块、来源、Trace ID 和关键词检索，展开后可查看请求参数、响应结果与异常堆栈；日志中密码、令牌等字段统一脱敏。切换到「原始进程日志」可直接查看进程 stdout / stderr，支持实时跟随和向前分页。

### 单点登录

在「系统管理 → 单点登录」维护 OIDC 身份提供方：填入 Issuer、Client ID、Client Secret 即可自动发现授权与令牌端点，保存后立即生效，无需重启。支持按提供方配置用户标识 / 邮箱 / 显示名 / 用户名 / 角色 claim 以及角色映射表；登录页会自动展示已启用的企业登录按钮。

### 模型配置

![模型配置](assets/img/model_management.png)

管理员维护大模型与语义模型目录：新增、编辑、删除、试连与切换当前模型，保存后自动清理智能体运行时缓存，界面只展示脱敏密钥。

### 定时任务

![定时任务](assets/img/schedules.png)

按一次性时间、固定间隔或 Cron 表达式创建任务，结果可交付固定内容或用当前聊天模型生成正文，Markdown / Word 产物经鉴权下载。

## 技术栈

| 模块 | 技术 |
|------|------|
| Web 框架 | FastAPI + Uvicorn |
| 智能体 | LangGraph, LangChain, DeepAgents, ag-ui-langgraph |
| 协议 | AG-UI（HTTP + SSE） |
| RAG | PostgreSQL + pgvector + pg_search，或 Elasticsearch（Dense Vector + BM25），检索统一走 BM25 + 向量 + RRF 混合检索 |
| 状态存储 | LangGraph checkpoint 与 Store（PostgreSQL / SQLite）、Run/Thread 事件表（PostgreSQL / SQLite） |
| 前端 | Next.js 15, React 19, TypeScript, CSS Modules |
| 执行后端 | Local Shell, Store Backend, OpenSandbox（Docker 容器沙箱）, CubeSandbox（E2B 兼容 MicroVM） |
| 认证 | 不透明访问令牌（`hashlib.scrypt` 密码哈希 + SHA-256 令牌哈希）；OIDC 单点登录基于 authlib |
| 可选组件 | Phoenix, Tavily, OpenSandbox Server, CubeSandbox Server |
| 包管理 | uv, pnpm |

## 项目结构

```text
deepclaw/
├── deepclaw/
│   ├── agent_registry.py    # Agent 基类与自动发现注册表
│   ├── agents/              # 智能体实现：general/ 通用智能体、rag/ 知识库智能体
│   ├── common/              # 向量库、Docling 解析与文本切分
│   ├── middleware/          # 业务开关、MCP、图表、NL2SQL、记忆、Python 执行、沙箱等
│   ├── patch/               # 第三方库补丁与适配
│   ├── sandbox/             # OpenSandbox 执行后端
│   ├── tools/               # 天气、网页抓取、检索、ask_user 等工具
│   ├── utils/               # 模型工厂、时间工具、token 计数
│   ├── web_backend/         # FastAPI 应用层：agui / agent / auth（含 sso）/ channels / common / skills / knowledge_bases / system_logs / system_analytics
│   ├── constant.py          # 路径等模块级常量
│   ├── main.py              # 主启动入口
│   └── settings.py          # 环境变量配置
├── frontend/                # Next.js 前端（独立启动，通过 pnpm dev 运行）
├── mcp2tool/                # FastMCP 转 LangChain 工具适配
├── docker/                  # 旧版手工中间件编排保留目录
├── assets/                  # README 图标与界面截图
├── docs/                    # 设计文档与历史归档
├── tests/                   # pytest 测试
├── .deepclaw/               # 运行时工作区：技能、图表、上传文件、SQLite 回退库
├── user_workspace/          # 用户工作区目录（opensandbox 模式每用户独立子目录）
├── .env.example             # 环境变量示例（不要提交 .env）
├── .sandbox.toml            # OpenSandbox Server 配置（opensandbox 模式必需）
├── deploy/                        # 标准 Compose、环境配置、PostgreSQL 与 OpenResty
│   ├── deploy.sh                  # 部署脚本入口（bash deploy/deploy.sh ...）
│   ├── docker-compose.app.yml     # 后端应用
│   ├── docker-compose.middleware.yml # RustFS、PostgreSQL、OpenResty
│   ├── environments/              # local、dev、test、pro 配置和证书
│   ├── openresty/                 # 网关配置
│   └── postgresql/                # PostgreSQL 镜像与初始化脚本
├── Dockerfile                     # 主服务镜像
├── Dockerfile.code-interpreter-rebuild  # OpenSandbox 代码解释器镜像重建
└── pyproject.toml                 # 依赖与可选 extras 定义
```

## 系统架构

```text
浏览器  ·  飞书  ·  钉钉  ·  微信 ClawBot
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ 边缘网关（deploy/openresty，可选）                                  │
│                                                                   │
│   TLS 终止 · 登录与 Run 限流 · 上传体积 1G · SSE 关缓冲 · WS 升级      │
└───────────────────────────────────────────────────────────────────┘
                    │
                    ▼
        POST /api/agui/runs          统一 AG-UI 入口，顶层 agentId 选择智能体
        GET  /api/agui/agents        可用智能体列表
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ FastAPI 应用层（deepclaw/web_backend）                             │
│                                                                   │
│   /api/auth/*       认证：登录、退出、用户与角色管理（注册默认关闭）    │
│   /api/auth/config  注册与 SSO 开关（公开）                        │
│   /health           容器内部存活探针；网关公开 /healthz               │
│   /api/agui/*       AG-UI：Run、Thread、SSE 事件流与重放            │
│   /api/agent/*      技能管理                                       │
│   /api/rag/*        知识库与文档管理                                │
│   /api/channels/*   渠道绑定与会话                                  │
│   /api/runtime-config  前端运行时路径配置                           │
└───────────────────────────────────────────────────────────────────┘
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ Agent 运行时                                                       │
│                                                                   │
│   AgentRegistry 自动发现 → AgentRuntimeCache 按智能体缓存图与管理器   │
│     ├─ agent   通用智能体：工具 / MCP / 技能 / 图表 / HITL / 计划     │
│     └─ rag     知识库智能体：RAGMiddleware 检索与重写                │
│                                                                   │
│   LangGraph checkpoint + store 承载会话状态、长期记忆与消息时间        │
└───────────────────────────────────────────────────────────────────┘
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ 基础设施                                                           │
│                                                                   │
│   PostgreSQL      状态、事件、元数据、pgvector 向量（可选统一存储）    │
│   Elasticsearch   向量 + 关键词检索（VECTOR_STORE_BACKEND 切换）     │
│   SQLite          未配置 PostgreSQL 时的回退存储                     │
│   Docker          OpenSandbox 沙箱容器（BACKEND_TYPE=opensandbox）       │
│   LLM 网关         任意 OpenAI 兼容接口                             │
│   Phoenix         分布式追踪（可选）                                 │
└───────────────────────────────────────────────────────────────────┘
```

### 客户端设备执行架构

设备能力横跨网页/IM、FastAPI 服务端与 Tauri/Rust 本机助手三层：网页不直接连接本机，所有指令经服务端任务队列中转；服务端只负责配对、任务排队和状态流转，设备原始凭据、文件读写、命令执行与审批都留在本机。实线表示一次 `device_*` 工具调用的主链路，虚线表示心跳和安装包/更新检查等辅助路径。

```mermaid
flowchart TB
  subgraph CLIENT["网页与 IM"]
    WEB["我的设备<br/>配对码 · 设备列表 · 任务记录 · 解绑 · 下载"]
    CHAT["聊天 / IM<br/>state.device_id"]
  end

  subgraph SERVER["FastAPI 服务端"]
    API["设备 API<br/>/api/devices/*"]
    WS["设备 WebSocket<br/>/api/devices/connect"]
    DS["DeviceStore<br/>配对码 · 连接租约 · 任务队列"]
    MW["DeviceToolsMiddleware<br/>动态注入 device_* 工具"]
    AGENT["通用 Agent<br/>LangGraph 工具调用"]
    PKG["安装包 / 更新分发<br/>/api/devices/installer<br/>/api/devices/updates/*"]
  end

  DB[("共享数据库<br/>PostgreSQL 或 .deepclaw/devices.db")]

  subgraph LOCAL["Tauri / Rust 本机助手"]
    PAIR["配对<br/>一次性码 → dd_ 令牌 → DPAPI / Secret Service"]
    RUNNER["Runner<br/>WSS · 心跳 · 重连 · revision"]
    JOURNAL["Journal（SQLite）<br/>任务去重 · 事件序号 · 待确认事件"]
    PERM["本机权限<br/>7 个工具开关 · 总开关 · 目录 · 审批模式"]
    EXEC["Executor<br/>read / write / edit / shell / grep / find / ls"]
    PANEL["React WebView 界面<br/>授权 · 审批 · 任务列表"]
    UPD["Rust 更新模块<br/>每小时检查，点击才安装"]
  end

  WEB -->|"登录令牌：生成配对码 / 轮询 / 取消 / 解绑"| API
  PAIR -->|"POST /pairings/claim"| API
  PAIR --> RUNNER
  CHAT -->|"本轮 device_id，空值禁用"| AGENT
  AGENT --> MW
  MW -->|"① 校验归属、在线、能力；稳定任务 ID 落库"| DS
  API --> DS
  DS <--> DB
  DS -->|"② 约 1 秒轮询未结束任务"| WS
  WS -->|"③ execute / cancel"| RUNNER
  RUNNER -->|"④ 先写本机 SQLite，再判定审批"| JOURNAL
  RUNNER --> PERM
  PERM -->|"请求批准：逐次确认"| PANEL
  PANEL -->|"批准 / 拒绝"| RUNNER
  PERM -->|"完全访问：自动执行"| EXEC
  RUNNER -->|"批准后执行"| EXEC
  EXEC -->|"⑤ 输出与终态"| JOURNAL
  JOURNAL -->|"⑥ 未确认事件按序号重传"| RUNNER
  RUNNER -->|"task_event"| WS
  WS -->|"事件落库 + event_ack"| DS
  DS -->|"⑦ 工具轮询到终态，返回 ToolMessage"| MW
  WS -.->|"心跳续租，30 秒离线"| DS
  WEB -.->|"下载安装包 / 查询发布状态"| PKG
  UPD -.->|"检查 latest.yml"| PKG
```

1. **配对与凭据**：网页生成 5 分钟有效的一次性配对码（服务端只存哈希），桌面端调用 `POST /api/devices/pairings/claim` 换取 `dd_` 设备令牌；Windows 使用 DPAPI 加密保存，Linux 使用系统 Secret Service 保存。
2. **连接与在线**：桌面端主动建立 `WSS /api/devices/connect`，数据库原子租约保证同一设备只有一个活动连接；每 10 秒心跳，30 秒无续租视为离线；连接断开后本机自动关闭访问。登录后网页每 10 秒刷新设备状态。
3. **本机授权**：总开关默认关闭、重启后仍关闭；授权目录、7 个具体工具开关（`read` / `write` / `edit` / `shell` / `grep` / `find` / `ls`）和审批模式只由本机设置，并以单调递增的 `revision` 上报。客户端提供轻量 4 个（`read` / `write` / `edit` / `shell`）和全量 7 个预设，默认全量；旧版 `files.read` / `files.write` / `command.run` 仅做兼容。目录、工具或开关变化会取消旧版本未完成任务。
4. **工具注入**：`DeviceToolsMiddleware` 在每次模型调用前按可信用户、在线开启状态和本轮 `device_id` 动态注入工具；未登录、设备关闭或本轮显式传空 `device_id` 时不注入，模型不能回退到服务端执行同名路径。
5. **任务与事件**：工具调用按「用户 + 设备 + 会话 + 工具调用 ID」生成稳定任务 ID；桌面端先写本机 SQLite 再审批或执行，输出和终态带单调序号确认重传；服务端拒绝状态回退，断线重连不重放已执行命令。取消先持久化意图，运行中的进程等实际退出后才报告取消；客户端重启时把未结束任务标为 `cancelled` 或 `uncertain`，禁止自动重跑。
6. **存储与分发**：`devices`、`device_pairings`、`device_tasks` 三张独立表随元数据库走 PostgreSQL 或 `.deepclaw/devices.db`；Windows 安装包、Linux AppImage 与 `latest.yml` 由只读路由分发；Windows 桌面端每小时检查、用户点击后才下载安装，Linux 版本通过重新下载安装包或包管理器更新。

更细的权限边界、审批模式和部署方式见 [客户端设备执行](docs/local-devices.md)。

## 快速开始

### 1. 环境要求

| 场景 | 依赖 |
|------|------|
| 运行后端 | Python `>= 3.12`、`uv`、Docker / Docker Compose |
| 运行前端 | Node.js `>= 18`、`pnpm` |

### 2. 安装依赖

#### 方式 A：uv 源码运行（推荐开发）

```bash
cp .env.example .env
uv sync --dev
```

按需追加可选能力：

```bash
uv sync --dev --extra pdf           # 知识库文档入库（旧命令兼容，PDF 依赖已默认安装）
uv sync --dev --extra graph-db      # NetworkX / Neo4j 图数据库
uv sync --dev --extra docling       # Docling 文档解析
uv sync --dev --extra elasticsearch # Elasticsearch 向量库
uv sync --dev --extra web-fetch     # Crawl4AI 网页抓取
uv sync --dev --extra mem0          # Mem0 长期记忆
uv sync --dev --extra oracle        # Oracle DDL fetcher
uv sync --dev --extra opensandbox   # sandbox 执行后端（OpenSandbox）
uv sync --dev --extra cubesandbox   # sandbox 执行后端（CubeSandbox）
uv sync --dev --extra feishu        # 飞书长连接
uv sync --dev --extra phoenix       # Phoenix 可观测性
uv sync --dev --extra object-storage # MinIO / S3 对象存储
```

> 知识库上传文档所需的 PDF 解析依赖已纳入默认安装。`pdf` extra 保留用于兼容旧安装命令。

#### 方式 B：pip 安装（推荐部署，不需要仓库源码）

项目已经配置为标准 Python 包，后端只提供 API 服务，不再托管前端静态页面；
前端需要单独使用 pnpm 启动（见下文「启动前端」）。

```bash
python -m venv .venv            # 建议使用独立虚拟环境
pip install .                   # 从当前目录安装；也可以直接装构建好的 wheel
pip install -e .                # 开发用：可编辑安装，改 Python 代码立即生效

pip install ".[elasticsearch]"       # 按需安装可选能力（extras 名同上文的 uv --extra）
```

安装完成后会提供 `deepclaw` 命令，等价于 `python -m deepclaw.main`：

```bash
deepclaw
```

配置读取顺序不变：在当前工作目录（或其上级目录）放置 `.env`，或用环境变量注入；
运行期数据目录按以下顺序解析，可用 `DEEPCLAW_HOME` 显式覆盖：

| 运行方式 | 数据目录 |
|------|------|
| 源码检出（仓库根目录存在 `pyproject.toml`） | `<仓库>/.deepclaw` |
| pip 安装（包位于 `site-packages`） | `~/.deepclaw` |
| 设置了 `DEEPCLAW_HOME` | `$DEEPCLAW_HOME` |

> `opensandbox` 执行模式额外需要 `.sandbox.toml`（仓库自带的会随安装包分发）；
> 找不到时会回退到数据目录下的同名文件。

### 3. 配置 `.env`

必需项（其余可保持默认）：

```dotenv
OPENAI_API_BASE=http://localhost:8082/v1
OPENAI_API_KEY=your-api-key
CHAT_MODEL_NAME=qwen3
EMBEDDING_MODEL_NAME=qwen3-embedding
```

存储与检索按部署形态配置：

```dotenv
# 只跑通用 Agent：可以不配 PostgreSQL，Run/Thread/检查点/长期记忆默认落本地 SQLite，重启保留
# 知识库/RAG 需要向量库，二选一：

# 方案 A：PostgreSQL + pgvector
DATABASE_URL=postgresql://admin:admin@localhost:5432/deepclaw
VECTOR_STORE_BACKEND=pgsql

# SQLite 示例（PostgreSQL 可省略）：DATABASE_URL=sqlite:///D:/deepclaw-data/deepclaw.db

# 方案 B：Elasticsearch
# VECTOR_STORE_BACKEND=elasticsearch
# ES_URL=http://localhost:9200
# ES_URSR=elastic
# ES_PWD=elastic@2024

# 知识库文件对象存储：默认本地，也可切换 RustFS 或 MinIO
OBJECT_STORAGE_PROVIDER=local
# LOCAL_STORAGE_ROOT=.deepclaw/workspace/object_storage
# OBJECT_STORAGE_PROVIDER=rustfs
# RUSTFS_ENDPOINT_URL=http://rustfs:9000
# RUSTFS_ACCESS_KEY=admin
# RUSTFS_SECRET_KEY=Talkweb2026
# 旧 MinIO 配置继续兼容
```

> 未配置 `DATABASE_URL` 时，会话状态默认持久化到本地 SQLite，单机重启不会丢失；
> 多实例部署共享会话状态需要配置 PostgreSQL 类型的 `DATABASE_URL`。

### 4. 启动主服务（本地方式）

本地方式与下一节的容器方式二选一，两者都监听 `7869`，不要同时启动。统一从 `main` 入口启动：

```bash
uv run python -m deepclaw.main
```

服务启动后：

- 后端 API：`http://localhost:7869/`
- AG-UI Runs：`POST /api/agui/runs`
- AG-UI Agents：`GET /api/agui/agents`
- Channels API：`/api/channels/*`

前端页面需要另行启动，见下方「启动前端」。

首次启动时，如果配置了 `AUTH_ADMIN_USERNAME` / `AUTH_ADMIN_PASSWORD` 且系统中还没有管理员，
会自动创建这个管理员账号。系统不提供游客访问，所有业务接口都要求携带有效登录令牌，
匿名请求一律返回 `401`，前端跳转 `/login` 使用账号密码登录。
公开注册默认关闭（`AUTH_ALLOW_REGISTRATION=false`），账号由管理员在「用户管理」中创建。代码中的 `AUTH_ADMIN_PASSWORD` 默认为空；部署配置必须设置强口令。创建账号、注册和重置密码统一要求至少 12 位、至少三类字符，并拒绝常见弱口令、连续字符、字符重复度过高和包含账号名的口令。

网关默认带 `X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、`Permissions-Policy` 和 `Content-Security-Policy-Report-Only`，隐藏 OpenResty/Next.js 具体版本。CSP 先观察报告，确认聊天 SSE、文件预览、WebSocket 和 RustFS 无违规后再改为强制策略。录音功能使用 `microphone=(self)`。

### 5. 使用标准 Compose 部署

标准部署由 `deploy/deploy.sh` 管理，前端静态资源随后端镜像发布，RustFS 保存文件，PostgreSQL 保存业务数据与向量，OpenResty 提供统一入口。部署配置位于 `deploy/environments/{local,dev,test,pro}`，不需要复制 `.env`。

```bash
cd frontend
pnpm build
cd ..
bash deploy/deploy.sh dev deploy
```

常用命令：

```bash
bash deploy/deploy.sh dev deploy app         # 只重建并部署应用
bash deploy/deploy.sh dev deploy rustfs      # 只启动 RustFS
bash deploy/deploy.sh dev deploy postgres    # 只启动 PostgreSQL
bash deploy/deploy.sh dev deploy gateway     # 只重启 OpenResty
bash deploy/deploy.sh dev deploy middleware  # 部署全部基础服务
bash deploy/deploy.sh dev restart backend
bash deploy/deploy.sh dev ps
bash deploy/deploy.sh dev logs
bash deploy/deploy.sh dev down
```

持久化数据落在 `config.env` 的 `DATA_BASE_DIR` 下：后端数据与应用日志分别在 `data/backend`、`logs/backend`，PostgreSQL、RustFS、网关配置与网关日志各自独立成目录。Compose 用具名卷绑定这些目录，卷名带路径后缀，改了 `DATA_BASE_DIR` 不会复用指向旧目录的卷；脚本会创建缺失目录、修正属主，并在检测到旧数据挂载且新目录为空时询问迁移、使用空目录或取消。

开发环境默认入口为 `http://127.0.0.1:8081/`。`GATEWAY_HTTPS_ENABLED=false`（默认）时网关只监听 HTTP；改成 `true` 后脚本生成 HTTPS 监听片段并要求 `GATEWAY_CERT_DIR` 下存在 `deepclaw.crt` 与 `deepclaw.key`。RustFS 控制台位于 `/rustfs/`，对象存储 API 经同一网关按 AWS SigV4 请求分流。应用、数据库和 RustFS 都不映射宿主机端口，只通过 `deepclaw` Docker 网络通信。

离线部署包：

```bash
bash deploy/deploy.sh save app 1.0.0
bash deploy/deploy.sh save middleware 1.0.0
bash deploy/deploy.sh pro save all 1.0.0
```

详细说明见 [生产发布与数据库迁移](docs/生产发布与数据库迁移.md)。

### 6. 启动 OpenSandbox 服务（可选，仅 opensandbox 模式需要）

如果使用 `BACKEND_TYPE=opensandbox`，需要额外启动 OpenSandbox Server 并拉取镜像：

```bash
# 拉取所需镜像
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/code-interpreter:v1.1.0
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/execd:release-1.3.1
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/egress:release-1.3.1

# 启动 OpenSandbox Server（需先配置 .sandbox.toml）
uvx opensandbox-server@1.3.1 --config .sandbox.toml
```

### 7. 启动前端

后端启动后，另开终端启动前端：

```bash
cd frontend
pnpm install
pnpm dev
```

前端地址：`http://localhost:3000`。开发服务器会把 `/api` 和 `/charts` 请求代理到后端 `http://127.0.0.1:7869`，
后端地址可通过环境变量 `DEEPCLAW_DEV_BACKEND_ORIGIN` 覆盖。后端不再托管 `frontend/out`，无需执行 `pnpm build`。

## API 接口

所有业务接口都要求登录；未携带 `Authorization: Bearer <token>` 或令牌失效时统一返回 `401`，
前端会跳转到登录页。
用户管理接口以及渠道全量范围等管理能力需要管理员角色。

### 认证

| 方法 | 路径 | 用途 |
|------|------|------|
| `GET` | `/api/auth/config` | 返回注册与 SSO 开关（公开） |
| `POST` | `/api/auth/register` | 注册普通用户并返回访问令牌（`AUTH_ALLOW_REGISTRATION=false` 时关闭，默认关闭） |
| `POST` | `/api/auth/login` | 用户名密码登录，连续失败会临时锁定 |
| `POST` | `/api/auth/logout` | 撤销当前访问令牌 |
| `GET` | `/api/auth/me` | 返回当前鉴权主体 |
| `GET` | `/api/auth/sso/providers` | 登录页可用的 SSO 登录方式（公开） |
| `GET` | `/api/auth/sso/{code}/start` | 跳转 IdP 授权页（授权码 + PKCE） |
| `GET` | `/api/auth/sso/{code}/callback` | IdP 回调，校验后签发本地令牌 |
| `GET` | `/api/auth/sso/config` | 管理员读取 SSO 配置（密钥仅返回掩码） |
| `POST` | `/api/auth/sso/config` | 管理员新增或修改提供方 |
| `POST` | `/api/auth/sso/config/delete` | 管理员删除提供方 |
| `POST` | `/api/auth/sso/config/test` | 管理员测试 OIDC 发现文档连通性 |
| `GET` | `/api/auth/sso/config/callback-url` | 生成需要登记到 IdP 的回调地址 |
| `POST` | `/api/auth/users/create` | 管理员创建用户（可指定角色） |
| `POST` | `/api/auth/users/list` | 管理员查询用户列表 |
| `POST` | `/api/auth/users/update-role` | 管理员调整用户角色 |
| `POST` | `/api/auth/users/update-status` | 管理员启用 / 停用用户 |
| `POST` | `/api/auth/users/update` | 管理员修改用户用户名与邮箱 |
| `POST` | `/api/auth/users/delete` | 管理员删除用户（禁止删除自己或最后一个管理员） |
| `POST` | `/api/auth/users/reset-password` | 管理员重置用户密码 |
| `GET` | `/api/auth/rbac/catalog/roles` | 角色目录（含在用账号数与直接权限） |
| `POST` | `/api/auth/rbac/catalog/roles` | 新建自定义角色 |
| `PATCH` | `/api/auth/rbac/catalog/roles/{role_id}` | 修改自定义角色名称与说明 |
| `DELETE` | `/api/auth/rbac/catalog/roles/{role_id}` | 删除未被使用的自定义角色 |
| `PUT` | `/api/auth/rbac/catalog/roles/{role_id}/permissions` | 原子替换角色权限 |
| `GET` | `/api/auth/rbac/catalog/permissions` | 可供界面勾选的功能权限目录 |

访问令牌是服务端不透明令牌（`la_` 前缀 + 随机串，数据库只存 SHA-256 哈希），默认 1 天有效。
停用用户或重置密码会即时撤销该用户全部令牌。

SSO 使用 OIDC 授权码 + PKCE，state、nonce 与 id_token 验签由 authlib 处理。提供方配置保存在数据库，
可在「系统管理 → 单点登录」维护，保存即生效；首次登录按 `SSO_AUTO_CREATE` 自动建号，
角色通过 claim 映射到本地角色。`SSO_ENABLED=false` 时仅保留本地账号登录。

### 运行时配置

| 方法 | 路径 | 用途 |
|------|------|------|
| `GET` | `/api/runtime-config` | 返回前端使用的 AG-UI Runs 与 Agents 路径；需要登录 |

### AG-UI（统一 Agent/RAG）

| 方法 | 路径 | 协议 | 用途 |
|------|------|------|------|
| `GET` | `/api/agui/agents` | REST | 查询可用智能体；需要登录 |
| `POST` | `/api/agui/runs` | AG-UI | 创建 Run，顶层 `agentId` 选择智能体 |
| `GET` | `/api/agui/runs/{run_id}/events` | AG-UI SSE | 续流或重放 Run 事件 |
| `GET` | `/api/agui/runs/{run_id}` | REST | Run Snapshot |
| `POST` | `/api/agui/runs/{run_id}/resume` | AG-UI | 恢复中断 Run |
| `POST` | `/api/agui/runs/{run_id}/cancel` | REST | 取消 Run |
| `GET` | `/api/agui/threads` | REST | Thread 列表 |
| `GET` | `/api/agui/threads/{thread_id}/runs` | REST | Thread 下的 Run 列表 |
| `GET` | `/api/agui/threads/{thread_id}/state` | REST | Thread 图状态 |
| `DELETE` | `/api/agui/threads/{thread_id}` | REST | 删除 Thread |

### Agent 管理

| 方法 | 路径 | 协议 | 用途 |
|------|------|------|------|
| `POST` | `/api/agent/skills/list` | REST | 技能列表 |
| `POST` | `/api/agent/skills/upload` | REST | 上传技能 zip |
| `POST` | `/api/agent/skills/delete` | REST | 删除技能 |

### 知识库

| 方法 | 路径 | 协议 | 用途 |
|------|------|------|------|
| `POST` | `/api/rag/knowledge-bases/list` | REST | 知识库分页列表 |
| `POST` | `/api/rag/knowledge-bases/create` | REST | 创建知识库 |
| `POST` | `/api/rag/knowledge-bases/detail` | REST | 知识库详情 |
| `POST` | `/api/rag/knowledge-bases/update` | REST | 更新知识库 |
| `POST` | `/api/rag/knowledge-bases/delete` | REST | 删除知识库 |
| `POST` | `/api/rag/knowledge-bases/bulk-delete` | REST | 批量删除知识库 |
| `POST` | `/api/rag/knowledge-bases/documents/list` | REST | 文档分页列表 |
| `POST` | `/api/rag/knowledge-bases/documents/detail` | REST | 文档切片详情 |
| `POST` | `/api/rag/knowledge-bases/documents/upload` | REST | 上传文档（返回 202，需轮询上传任务） |
| `POST` | `/api/rag/knowledge-bases/documents/upload-tasks` | REST | 轮询文档上传任务进度 |
| `POST` | `/api/rag/knowledge-bases/documents/upload-tasks/retry` | REST | 重新排队失败的上传任务 |
| `POST` | `/api/rag/knowledge-bases/documents/upload-tasks/delete` | REST | 删除失败的上传任务记录 |
| `POST` | `/api/rag/knowledge-bases/documents/update` | REST | 更新文档展示名 |
| `POST` | `/api/rag/knowledge-bases/documents/delete` | REST | 删除文档 |
| `POST` | `/api/rag/knowledge-bases/documents/bulk-delete` | REST | 批量删除文档 |
| `POST` | `/api/rag/knowledge-bases/documents/chunks/update` | REST | 修改单个切片正文或启停状态 |

### Channels

| 方法 | 路径 | 协议 | 用途 |
|------|------|------|------|
| `GET` | `/api/channels/bindings` | REST | 查询渠道绑定列表（`scope=my\|all`） |
| `POST` | `/api/channels/feishu/events` | REST | 飞书事件入口 |
| `POST` | `/api/channels/feishu/bindings` | REST | 创建飞书绑定 |
| `DELETE` | `/api/channels/feishu/bindings/{binding_id}` | REST | 删除飞书绑定 |
| `POST` | `/api/channels/dingtalk/events` | REST | 钉钉事件入口 |
| `POST` | `/api/channels/weixin-clawbot/bindings` | REST | 创建微信 ClawBot 绑定 |
| `POST` | `/api/channels/weixin-clawbot/bindings/{binding_id}/qrcode` | REST | 刷新微信 ClawBot 绑定二维码 |
| `GET` | `/api/channels/weixin-clawbot/bindings/{binding_id}/qrcode/status` | REST | 查询微信 ClawBot 绑定二维码状态 |
| `DELETE` | `/api/channels/weixin-clawbot/bindings/{binding_id}` | REST | 删除微信 ClawBot 绑定 |
| `POST` | `/api/channels/weixin-clawbot/poll` | REST | 拉取微信 ClawBot 待处理消息 |
| `GET` | `/api/channels/jobs` | REST | 查询待处理与异常消息（`scope=my\|all`） |
| `POST` | `/api/channels/jobs/{job_id}/actions` | REST | 补发已有结果或人工结束异常任务 |
| `GET` | `/api/channels/sessions` | REST | 列出渠道会话 |
| `PATCH` | `/api/channels/sessions/{session_id}` | REST | 更新会话回复模式 |

## 使用示例

以下示例假设服务运行在 `http://localhost:7869`。所有业务请求都必须携带
`Authorization: Bearer <token>` 头，未登录会返回 `401`。

### 获取访问令牌

```bash
TOKEN=$(curl -s -X POST http://localhost:7869/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"deepclaw","password":"Admin123456"}' \
  | python -c "import json,sys; print(json.load(sys.stdin)['token'])")
```

### 通用 Agent 问答

`agentId` 省略时使用默认智能体 `agent`。`threadId` 决定会话归属，同一个 `threadId` 会自动续接历史。

```bash
curl -X POST http://localhost:7869/api/agui/runs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "agentId": "agent",
    "threadId": "demo-thread",
    "runId": "run-demo-1",
    "state": {
      "internet_search": false,
      "deep_thinking": true
    },
    "messages": [
      { "id": "msg-1", "role": "user", "content": "帮我查一下明天上海的天气" }
    ],
    "tools": [],
    "context": [],
    "forwardedProps": {}
  }'
```

返回 `202` 与 Run 快照（`runId` / `threadId` / `agentId` / `status` / `lastEventId`）。

### 订阅事件流

```bash
curl -N http://localhost:7869/api/agui/runs/run-demo-1/events \
  -H "Authorization: Bearer $TOKEN" \
  -H "Last-Event-ID: run-demo-1:12"
```

事件为标准 AG-UI 事件（`TEXT_MESSAGE_CONTENT`、`TOOL_CALL_START`、`TOOL_CALL_RESULT` 等）。
带上 `Last-Event-ID` 可以从指定序号重放，断线重连不会丢事件。

### 恢复中断（人工确认）

工具调用被配置为需要审批时，服务会以 `RUN_FINISHED.outcome` 返回中断信息。恢复走**同一个 Run**，
把决策放进顶层 `resume[]`：

```bash
curl -X POST http://localhost:7869/api/agui/runs/run-demo-1/resume \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "agentId": "agent",
    "threadId": "demo-thread",
    "runId": "run-demo-1",
    "messages": [
      { "id": "msg-1", "role": "user", "content": "帮我查一下明天南阳的天气" }
    ],
    "resume": [
      {
        "interruptId": "interrupt-1",
        "status": "resolved",
        "payload": { "decisions": [ { "type": "approve" } ] }
      }
    ]
  }'
```

### 知识库问答

`index_names` 是知识库详情中 `passage_index` 组成的列表，可一次传入多个知识库一起检索：

```bash
curl -X POST http://localhost:7869/api/agui/runs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "agentId": "rag",
    "threadId": "rag-thread",
    "runId": "rag-run-demo-1",
    "state": {
      "index_names": ["kb_xxx_passages", "kb_yyy_passages"],
      "deep_thinking": false
    },
    "messages": [
      { "id": "msg-1", "role": "user", "content": "这份文档的核心结论是什么？" }
    ],
    "tools": [],
    "context": [],
    "forwardedProps": {}
  }'
```

### 创建知识库并上传文档

```bash
# 创建知识库（归属用户由服务端从令牌推导）
curl -X POST http://localhost:7869/api/rag/knowledge-bases/create \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"user_id":"demo-user","name":"产品文档","description":"示例知识库"}'

# 上传文档（默认安装已包含 PDF 解析依赖）
curl -X POST http://localhost:7869/api/rag/knowledge-bases/documents/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "user_id=demo-user" \
  -F "knowledge_base_id=<knowledge_base_id>" \
  -F "files=@./产品介绍.md"
```

### 查询 Thread

```bash
curl http://localhost:7869/api/agui/threads -H "Authorization: Bearer $TOKEN"
curl http://localhost:7869/api/agui/threads/demo-thread/runs -H "Authorization: Bearer $TOKEN"
curl http://localhost:7869/api/agui/threads/demo-thread/state -H "Authorization: Bearer $TOKEN"
```

`/state` 返回 LangGraph 图状态，并额外附带 `message_created_at`
（`messageId -> UTC ISO8601`），用于前端展示每条消息的真实时间。

## 配置说明

### 必填环境变量

| 变量 | 说明 |
|------|------|
| `OPENAI_API_BASE` | OpenAI 兼容 LLM 网关地址 |
| `OPENAI_API_KEY` | LLM 网关密钥 |
| `CHAT_MODEL_NAME` | 聊天模型名称 |
| `EMBEDDING_MODEL_NAME` | 向量模型名称，知识库入库与检索使用 |

### 存储与检索

| 变量 | 说明 |
|------|------|
| `DATABASE_URL` | 统一数据库连接（SQLAlchemy URL），支持 PostgreSQL 与 SQLite。未配置时默认使用 `.deepclaw/deepclaw.db`；配置后 Run/Thread、检查点、长期记忆、认证、渠道与知识库元数据统一落库 |
| `DATABASE_SCHEMA` | 可选；当前仅 PostgreSQL 支持，例如 `app`。缺失时由开发启动或生产迁移任务创建 |
| `DATABASE_MANAGED_MIGRATIONS` | 当前仅 PostgreSQL 支持；生产为 `true`，启动只核对迁移版本。开发默认 `false`，启动时自动建表 |
| `VECTOR_STORE_BACKEND` | 向量库后端：`sqlite`（默认，SQLite + sqlite-vec 单文件）、`pgsql`（PostgreSQL + pgvector）、`elasticsearch`，或 `none`（不启用知识库） |
| `SQLITE_VECTOR_DB_PATH` | `VECTOR_STORE_BACKEND=sqlite` 时的数据库文件路径，默认 `.deepclaw/vector.db` |
| `ES_URL` | `VECTOR_STORE_BACKEND=elasticsearch` 时的 Elasticsearch 地址 |
| `ES_URSR` / `ES_PWD` | Elasticsearch 用户名与密码 |
| `OBJECT_STORAGE_PROVIDER` | 知识库文件对象存储：`local`（默认）、`minio` 或 `rustfs` |
| `LOCAL_STORAGE_ROOT` | 本地对象存储根目录，默认 `.deepclaw/workspace/object_storage`；实际路径为 `root/bucket_name/file_path` |
| `MINIO_ENDPOINT_URL` / `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | `OBJECT_STORAGE_PROVIDER=minio` 时必填，用于兼容旧部署 |
| `RUSTFS_ENDPOINT_URL` / `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY` | `OBJECT_STORAGE_PROVIDER=rustfs` 时必填 |

### 无中间件模式（最小依赖）

不装 PostgreSQL / Elasticsearch / MinIO / Docker 也能跑：向量库默认就是 SQLite +
[sqlite-vec](https://github.com/asg017/sqlite-vec)，其余数据落在本地 SQLite 与本地对象存储目录（`HOME_PATH`）。

```dotenv
OPENAI_API_BASE=http://localhost:8082/v1
OPENAI_API_KEY=your-api-key
CHAT_MODEL_NAME=qwen3

# 默认就是 sqlite，无需额外服务；如需关闭知识库可改为 none
VECTOR_STORE_BACKEND=sqlite
# SQLITE_VECTOR_DB_PATH=.deepclaw/vector.db
BACKEND_TYPE=local_shell
```

| 能力 | 无中间件时 |
|------|------|
| 通用对话、工具调用、图表、技能、MCP | 可用 |
| 登录鉴权、RBAC、用户管理 | 可用（`.deepclaw/auth.db` + `.deepclaw/rbac.db`） |
| 渠道绑定、设备配对、定时任务 | 可用（各自 SQLite） |
| 会话历史与 Thread | 可用（`.deepclaw/deepclaw.db`，含检查点与长期记忆，重启保留；多实例共享需 PostgreSQL 类型的 `DATABASE_URL`） |
| 知识库 / RAG | 可用，向量与切片都存在 `.deepclaw/vector.db` |
| 沙箱隔离执行 | 不可用，需 OpenSandbox（`BACKEND_TYPE=opensandbox`） |

> 单机本地运行默认已经持久化会话历史，无需安装 PostgreSQL；需要多实例共享时，再把 `DATABASE_URL` 指向 PostgreSQL。
### 智能体管理

管理员可从侧边栏进入「智能体管理」，选择所有新会话默认使用的轻量或深度模式，并配置 `BACKEND_TYPE` 执行后端。配置保存在统一元数据数据库；已有会话保持创建时固定的模式，后续智能体运行使用新的执行后端。

### 模型管理

管理员登录后可从侧边栏进入「模型管理」，修改 OpenAI 兼容网关地址、API Key、聊天模型、向量模型和上下文窗口。配置保存到运行期数据目录，API Key 只返回脱敏值；保存后会清理智能体运行时缓存，新的请求立即使用新配置。

### 常用可选环境变量

| 变量 | 说明 |
|------|------|
| `HOST` / `PORT` | 监听地址与端口，默认 `0.0.0.0:7869` |
| `BACKEND_TYPE` | 首次初始化时的执行后端：`local_shell`（默认）/ `store` / `opensandbox` / `cube_sandbox`；之后由「智能体管理」维护 |
| `AGENT_RUNTIME_MODE` | 首次初始化时新对话的默认模式：`standard`（轻量，默认）/ `deep`（深度）；之后由「智能体管理」维护 |
| `BACKGROUND_TASKS_ENABLED` | 深度模式是否启用 DeepClaw 原生后台任务运行时（工具可在 `execution_mode` 中选择 sync/async），默认 `true` |
| `BACKGROUND_TASK_TIMEOUT_SECONDS` | 单个后台任务超时秒数，默认 `1800` |
| `BACKGROUND_TASK_MAX_CONCURRENT` | 单进程并发执行的后台任务上限，默认 `8` |
| `BACKGROUND_TASK_HEARTBEAT_SECONDS` | 后台任务租约心跳刷新间隔，默认 `10` 秒 |
| `BACKGROUND_TASK_RECOVERY_STALE_SECONDS` | 启动恢复只清理心跳早于该秒数的遗留任务，默认 `30` 秒 |
| `BACKGROUND_TASK_RESULT_MAX_CHARS` | 后台任务结果写入存储并注入模型上下文的最大字符数，默认 `20000` |
| `OPEN_SANDBOX_CODE_INTERPRETER_IMAGE` | Sandbox 代码解释器镜像地址（默认：`sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/code-interpreter:v1.1.0`） |
| `TAVILY_API_KEY` | 启用联网搜索工具 |
| `USE_TOOL_SEARCH` | 启用延迟工具搜索 |
| `USE_COPILOTKIT` | 启用 CopilotKit 中间件 |
| `MCP_CONFIG` | 首次启动写入全局 MCP 配置的种子（JSON）；后续由管理员在 MCP 管理中维护 |
| `PHOENIX_COLLECTOR_ENDPOINT` | 启用 Phoenix tracing |
| `DATABASE_AGENT_POOL_MIN_SIZE` | PostgreSQL 模式下 LangGraph 检查点和长期记忆连接池的最小连接数，默认 `2`；SQLite 不生效 |
| `DATABASE_CHECKPOINTER_POOL_MAX_SIZE` | PostgreSQL 模式下检查点连接池最大连接数，默认 `20`；SQLite 不生效 |
| `DATABASE_STORE_POOL_MAX_SIZE` | PostgreSQL 模式下长期记忆连接池最大连接数，默认 `20`；SQLite 不生效 |
| `DATABASE_AGENT_POOL_TIMEOUT_SECONDS` | PostgreSQL 模式下 LangGraph 连接池获取连接的等待上限，默认 `30` 秒；SQLite 不生效 |
| `TIKTOKEN_CACHE_DIR` | tokenizer 缓存目录；Docker 镜像内置 `/opt/tiktoken-cache`，离线运行无需下载 |
| `AUTH_ADMIN_USERNAME` / `AUTH_ADMIN_PASSWORD` | 首次启动时自举的管理员账号；代码默认密码为空，部署配置应设置强口令 |
| `CORS_ALLOW_ORIGINS` | 跨域允许来源，逗号分隔；默认 `*`，通配模式关闭浏览器凭据 |
| `AUTH_TOKEN_EXPIRE_DAYS` | 访问令牌有效期天数，默认 `1` |
| `AUTH_ALLOW_REGISTRATION` | 是否开放公开注册，默认 `false`，账号由管理员创建 |
| `AUTH_LOGIN_MAX_ATTEMPTS` | 连续登录失败触发账号锁定的次数，默认 `5` |
| `AUTH_LOGIN_LOCK_MINUTES` | 登录失败后的锁定时长（分钟），默认 `15` |
| `SSO_ENABLED` | 是否启用 OIDC 单点登录，默认 `false` |
| `SSO_STATE_SECRET` | 会话与 state 签名密钥；`SSO_ENABLED=true` 时必填且至少 32 字符 |
| `SSO_AUTO_CREATE` | SSO 首次登录是否自动建号，默认 `true` |
| `SSO_DEFAULT_ROLE` | SSO 未命中角色映射时的默认角色，默认 `user` |
| `SSO_REDIRECT_BASE` | 对外访问根地址，用于生成回调地址与登录跳转；留空使用当前请求地址 |
| `SSO_PROVIDERS_SEED` | 可选：首次启动导入的提供方 JSON；导入后以数据库配置为准，避免双源漂移 |
| `SYSTEM_LOG_DIR` | 结构化日志与原始控制台日志目录，默认 `<DEEPHOME>/logs/backend` |
| `SYSTEM_LOG_RETENTION_DAYS` | 结构化日志保留天数，默认 `15` |
| `AGUI_RUN_RETENTION_SECONDS` | Run 与事件的保留时长，默认 `3600` |
| `AGUI_THREAD_RETENTION_SECONDS` | Thread 索引保留时长；默认 `0` 表示不自动过期 |
| `AGUI_RUN_MAX_EVENTS` | 单个 Run 的事件数量上限，默认 `2000` |
| `AGUI_RUN_CLEANUP_INTERVAL_SECONDS` | 过期清理任务间隔，默认 `60` |
| `AGUI_RUN_POLL_INTERVAL_SECONDS` | 事件流兜底轮询间隔（PostgreSQL 下由 NOTIFY 即时唤醒），默认 `0.5` |
| `CHART_PUBLIC_URL` | 图表对外访问前缀，留空则返回相对路径 `/charts/xxx.png` |
| `CHART_RETENTION_HOURS` / `CHART_MAX_FILES` | 图表文件保留时长与数量上限 |
| `CHANNEL_AGENT_API_URL` | 渠道网关调用 Agent 的完整地址；留空时自动使用当前服务的 `/api/agui/runs` |
| `CHANNEL_AGENT_CONNECT_TIMEOUT_SECONDS` | 渠道调用 Agent 的连接超时，默认 10 秒 |
| `CHANNEL_AGENT_READ_TIMEOUT_SECONDS` | SSE 单次读取等待超时，默认 90 秒 |
| `CHANNEL_AGENT_STREAM_RETRIES` | SSE 断流重连次数，默认 3，恢复同一 Run |
| `WEIXIN_CLAWBOT_*` | 微信 ClawBot 相关配置 |

## 沙箱模式（多用户工作隔离）

当 `BACKEND_TYPE=opensandbox` 时，系统使用 [OpenSandbox](https://github.com/opensandbox/opensandbox) 为每个用户创建独立的 Docker 容器作为执行环境，实现多用户工作隔离。

### 隔离机制

| 隔离维度 | 说明 |
|----------|------|
| 容器隔离 | 每个用户拥有独立的 OpenSandbox 容器，进程和文件系统完全隔离 |
| 工作区隔离 | 每个用户的工作区映射到 `user_workspace/{user_id}/.deepclaw/`，通过 Docker bind mount 挂载 |
| 技能目录隔离 | 私有技能目录（`/.deepclaw/workspace/skills`）随用户独立挂载，同时共享公共技能目录（`/workspace/skills`） |
| 会话历史隔离 | 对话历史写入各自独立的 `conversation_history` 目录 |
| 生命周期管理 | 每次 Agent 执行完毕后，`OpenSandboxKillMiddleware` 自动杀死当前用户沙箱并清理状态 |

### 执行流程

1. 智能体读取数据库中的全局执行后端配置；首次初始化时沿用部署环境 `BACKEND_TYPE`，若为 `opensandbox` 则加载 `OpenSandbox` 后端
2. 首次执行时，`get_sandbox()` 为当前 `user_id` 创建新沙箱，在 runtime store 中持久化 `sandbox_id`
3. 后续执行复用已有沙箱（通过 `sandbox_id` 重连）
4. 沙箱内支持：命令执行（`execute`）、文件读写（`write`/`read`）、文件编辑（`edit`）、文件上传下载（`upload_files`/`download_files`）
5. Agent 执行完毕后，`OpenSandboxKillMiddleware.after_agent` 自动杀死沙箱并删除 store 中的记录

### 前提条件

- Docker 环境
- OpenSandbox Server 已启动（参考上文步骤 6）
- 正确配置 `.sandbox.toml`（项目根目录已有示例配置）
- 安装 `opensandbox` 额外依赖：`uv sync --dev --extra opensandbox`

### 配置文件 `.sandbox.toml`

项目根目录的 `.sandbox.toml` 是 OpenSandbox Server 的配置文件，关键项：

```toml
[server]
host = "127.0.0.1"
port = 8089

[runtime]
type = "docker"
execd_image = "sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/execd:release-1.3.1"

[storage]
allowed_host_paths = ["/path/to/deepclaw"]
```

`allowed_host_paths` 必须填写项目根目录的绝对路径，否则 bind mount 会被拒绝。

### CubeSandbox 模式（可选）

`BACKEND_TYPE=cube_sandbox` 时，系统通过 CubeSandbox 的 E2B 兼容 API 为每个用户创建独立 MicroVM。相比 OpenSandbox 的 Docker 容器方案，隔离更强（独立内核），资源开销更低。

前提条件：

- CubeSandbox Server 已部署并可访问（Linux x86_64 + KVM/PVM，默认 API 端口 `3000`）
- 已创建模板并取得 `template_id`
- 安装依赖：`uv sync --dev --extra cubesandbox`

推荐环境变量：

```bash
BACKEND_TYPE=cube_sandbox
CUBE_SANDBOX_API_URL=http://127.0.0.1:3000
CUBE_SANDBOX_API_KEY=e2b_000000
CUBE_SANDBOX_TEMPLATE=<your-template-id>

# 可选
CUBE_SANDBOX_TIMEOUT_SECONDS=1800
CUBE_SANDBOX_COMMAND_TIMEOUT_SECONDS=600
CUBE_SANDBOX_USE_VOLUMES=true
```

隔离方式：

- 每个用户一个独立沙箱，并挂载 `/.deepclaw`、`/conversation_history` 两个独立 volume
- 公共技能按用户复制进各自沙箱的 `/shared_workspace`，不做跨用户共享挂载
- Agent 结束后 `CubeSandboxKillMiddleware` 回收沙箱，volume 保留用户文件
- 如果 CubeSandbox 版本不支持 volume，可设 `CUBE_SANDBOX_USE_VOLUMES=false`；此时沙箱仍相互隔离，但回收后文件不保留

如果 CubeSandbox 使用自签名 HTTPS 证书，按官方文档设置 `SSL_CERT_FILE` 指向 mkcert CA。

## 常见说明

- 前后端分离：后端只提供 API，不再挂载 `frontend/out`；前端通过 `cd frontend && pnpm dev` 独立启动。
- 默认工作区位于 `.deepclaw/workspace`，技能包、图表与上传的原始文件都在这里。
- 未配置 `DATABASE_URL` 时，认证、渠道、知识库、Run/Thread、LangGraph 检查点与长期记忆统一落 `.deepclaw/deepclaw.db`，
  **单机重启后会话仍保留**；配置 SQLite 类型的 `DATABASE_URL` 时直接使用该 SQLite 文件，多实例共享仍需 PostgreSQL。
- 未携带令牌访问统一返回 `401`，所有业务接口都要求登录；只有用户管理等管理能力进一步要求管理员角色。
- 所有数据库操作都基于 SQLModel 异步会话，不要在 Web 层引入同步数据库调用。
- 沙箱模式（`BACKEND_TYPE=opensandbox`）需要先启动 OpenSandbox Server 并正确配置 `.sandbox.toml`，详见上方的「沙箱模式」章节。
- 新增智能体不需要改动 Web 路由：在 `deepclaw/agents/<name>/agent.py` 定义 `Agent` 子类即可被自动发现，
  前端通过 `GET /api/agui/agents` 拿到列表，用顶层 `agentId` 调用。
- `CronMiddleware` 已提供 cron 工具，但默认 Agent 未启用；需要时在 Agent 的 middleware 列表中显式加入。
- `.env` 含密钥，不要提交到 Git；仓库只维护 `.env.example`。

## License

Apache-2.0

生产发布使用 `bash deploy/deploy.sh`。脚本在启动新版前执行数据库迁移，说明见 [生产发布与数据库迁移](docs/生产发布与数据库迁移.md)。开发环境仍可直接启动，不强制走托管迁移。
