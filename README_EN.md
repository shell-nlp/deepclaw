<p align="right">
  <strong>🇨🇳 <a href="README.md">中文</a></strong> | 🇬🇧 English
</p>

<p align="center">
  <img src="assets/img/logo.png" alt="DeepClaw" width="360">
</p>

<p align="center">
  <strong>A ready-to-deploy enterprise agent workspace</strong><br>
  One FastAPI process serving the AG-UI runtime, knowledge bases, skills, channels and the frontend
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
  <a href="#quick-start">Quick Start</a>
  ·
  <a href="#core-features">Core Features</a>
  ·
  <a href="#screenshots">Screenshots</a>
  ·
  <a href="#api-endpoints">API</a>
  ·
  <a href="#configuration">Configuration</a>
  ·
  <a href="#project-structure">Structure</a>
</p>

DeepClaw turns the "agent runtime" and everything around it into one deployable service: the browser and IM
channels speak the same AG-UI run protocol, general and RAG agents are selected by a single top-level
`agentId`, conversation state is persisted by LangGraph checkpoints, and frontend and backend are deployed
separately (the frontend is started independently with pnpm).

It fits these situations:

- You need one unified entry point for several business agents (general assistant, knowledge base Q&A, your own agents later).
- You need to wire agents into internal channels such as Feishu / DingTalk / WeChat, with multiple bindings per user.
- You need human approval before tool execution, or the agent needs to ask the user a question mid-run.
- You need private deployment: any OpenAI-compatible model gateway, your own PostgreSQL for state.

## Core Features

| Feature | Description |
|---------|-------------|
| Unified AG-UI runtime | Browser and channels both call `/api/agui/runs`; the top-level `agentId` picks the agent; SSE streaming with `Last-Event-ID` replay |
| Automatic agent discovery | Add `deepclaw/agents/<name>/agent.py` with an `Agent` subclass and the registry picks it up — no routing changes |
| Sessions and state | Thread ownership, run records, event cache and graph state persist in local SQLite by default; PostgreSQL enables sharing across instances |
| General agent | Built on LangGraph / DeepAgents with weather, web fetch and search tools, plus MCP config and skill packages |
| RAG knowledge base | Knowledge base creation, document upload, chunk inspection, graph retrieval, and a dedicated RAG agent |
| Multimodal input | AG-UI `messages` accept text plus image content blocks, converted by the adapter before reaching the model |
| Human in the loop | Per-tool approval with approve / edit / reject; interrupts are exposed via `RUN_FINISHED.outcome` and resumed with the standard `resume[]` |
| Skill management | List, upload and delete skill packages stored in the workspace skills directory |
| Channels | Feishu, DingTalk and WeChat ClawBot built in, with "binding" as the multi-user boundary |
| Chart tool | Nine matplotlib chart renderers with an optional public URL prefix, served directly by the service |
| Scheduled tasks (optional) | `CronMiddleware` exposes add / list / remove cron jobs as agent tools, but it is not enabled by default |
| Auth and accounts | Opaque access tokens (SHA-256 at rest, revocable immediately) with admin/user roles; local accounts and OIDC single sign-on; every endpoint requires account/password login |
| Usage overview and logs | Admins can inspect online users, daily/monthly/total question counts and per-account usage, then search structured logs or raw process logs |
| Single sign-on (SSO) | OIDC authorization code + PKCE with issuer discovery; providers are managed in the admin UI with claim and role mapping, and take effect immediately |
| Execution backends | `local_shell`, `store`, `opensandbox` and `cube_sandbox` |
| Multi-user sandbox isolation | In `opensandbox` mode each user gets a dedicated OpenSandbox container; workspaces and history are isolated while shared skills/memory can be configured |
| Frontend | Next.js + React chat UI, built and served by FastAPI at `/` |
| Observability | Optional Phoenix tracing and Tavily search; session state uses local SQLite persistence by default and can switch to PostgreSQL for shared deployments |

## Screenshots

### Client devices

The "My devices" page pairs multiple computers and shows permissions and task records. Install the [desktop assistant](desktop/README.md), select local directories, enable access locally, then select the device in chat. Local approval has two modes: request approval before writes and commands, or automatically execute enabled capabilities. The installed assistant checks for updates hourly and only downloads and installs when the user clicks to update. Access turns off after disconnect or exit. The desktop uses Tauri v2 + Rust on Windows and Linux with the existing Python server. See [deployment and permission boundaries](docs/local-devices.md) and [client device execution architecture](#client-device-execution-architecture) for the implementation flow.

![Web device management](assets/img/devices-web.png)

![Desktop access, approval modes and updates](assets/img/devices-desktop.png)

These cover the main workflows: chat with streaming tool calls, human approval, knowledge bases, skills,
MCP management, the channel binding center and user management. Screenshots show the current UI as of
November 2, 2026, using isolated demo data. Images live in `assets/img/`.

### Login

![Login](assets/img/login.png)

Username is the only login identifier. The display name is optional and falls back to the username when blank. Email is profile-only and not used for login. Public registration is
disabled by default and accounts are created by admins. Unauthenticated
visits are redirected to this page.

### Chat

![Chat](assets/img/chat.png)

The single entry point for agent conversations, streaming tool output and core interactions.

### Human in the Loop

![Human in the Loop](assets/img/human_in_the_loop.png)

The approval and argument-editing flow once a tool call requires human confirmation.

### Knowledge Base Management

![Knowledge Base](assets/img/knowledge_base.png)

Knowledge base list, library detail, paginated documents and chunk details.

### Skill Management

![Skill Management](assets/img/skill_management.png)

Upload, delete and maintain skill packages in the workspace skills directory.

### MCP Management

![MCP Management](assets/img/mcp_management.png)

Maintain MCP configuration and control whether general agent requests carry MCP server definitions.

### Channel Management

![Channel Management](assets/img/channels_management.png)

A unified binding center: one user can hold multiple Feishu / WeChat bindings, each with its own QR code,
status and delete action.

### User Management

![User Management](assets/img/user_management.png)

Admins can create users, change roles, enable/disable accounts and reset passwords; disabling or resetting
immediately revokes every token of that user.

### Role Management

![Role Management](assets/img/role_management.png)

Role management is its own page: a role list on the left, and a permission matrix grouped by module
(knowledge base / capabilities & connections / user management / role management / model management)
on the right. Saving applies immediately.

- Built-in roles `admin` / `user` are read-only; custom roles can be created, renamed and deleted
- The permission catalog is defined by the backend, so every checkbox maps to a real server-side rule
- Knowledge base, skills, channels and devices enforce the role policy of the signed-in account; unauthenticated requests get `401`
- A role still assigned to accounts cannot be deleted
- With multiple workers, a policy change reaches every process within seconds via a revision counter

### Usage Overview

Admins can inspect online accounts, daily / monthly / total question counts and per-account usage. Online
users are deduplicated by browser-tab heartbeat: the page renews every 45 seconds and an account drops
offline after 2 minutes without renewal. Usage is recorded when a new run is created.

### Log Management

Structured logs can be filtered by time range, level, business module, source, trace ID and keyword.
Expanding a row shows request parameters, response results and exception stack traces with secrets
masked. Switching to "raw process log" shows process stdout / stderr with live follow and backward paging.

### Single Sign-On

Maintain OIDC identity providers under System Management → Single Sign-On. Entering the issuer, client ID
and client secret is enough to discover endpoints, and saving takes effect without a restart. Each provider
can map subject / email / name / username / role claims and a role mapping table; enabled providers appear
as buttons on the login page.

### Model Management

![Model Management](assets/img/model_management.png)

Admins maintain the chat and embedding model catalog: add, edit, delete, test and activate models. Saving
clears the agent runtime cache, and the UI only shows masked secrets.

### Scheduled Tasks

![Scheduled Tasks](assets/img/schedules.png)

Create tasks with a one-off time, a fixed interval or a cron expression; results can be fixed content or
generated by the current chat model, and Markdown / Word artifacts are downloaded through authenticated links.

## Tech Stack

| Layer | Technology |
|-------|------------|
| Web framework | FastAPI + Uvicorn |
| Agents | LangGraph, LangChain, DeepAgents, ag-ui-langgraph |
| Protocol | AG-UI (HTTP + SSE) |
| RAG | PostgreSQL + pgvector + pg_search, or Elasticsearch (dense vector + BM25), with all retrieval going through BM25 + vector + RRF hybrid search |
| State | LangGraph checkpoints and Store (PostgreSQL / SQLite), run & thread event tables (PostgreSQL / SQLite) |
| Frontend | Next.js 15, React 19, TypeScript, CSS Modules |
| Execution backends | Local Shell, Store Backend, OpenSandbox (Docker sandbox), CubeSandbox (E2B-compatible MicroVM) |
| Auth | Opaque access tokens (`hashlib.scrypt` password hashing + SHA-256 token hashing); OIDC single sign-on via authlib |
| Optional | Phoenix, Tavily, OpenSandbox Server, CubeSandbox Server |
| Tooling | uv, pnpm |

## Project Structure

```text
deepclaw/
├── deepclaw/
│   ├── agent_registry.py    # Agent base class and auto-discovery registry
│   ├── agents/              # Agent implementations: general/, rag/
│   ├── common/              # Vector stores, Docling parsing and text splitting
│   ├── middleware/          # Business toggles, MCP, charts, NL2SQL, memory, Python execution, sandbox
│   ├── patch/               # Third-party patches and adapters
│   ├── sandbox/             # OpenSandbox execution backend
│   ├── tools/               # Weather, web fetch, search, ask_user
│   ├── utils/               # Model factory, time helpers, token counting
│   ├── web_backend/         # FastAPI app layer: agui / agent / auth (incl. sso) / channels / common / skills / knowledge_bases / system_logs / system_analytics
│   ├── constant.py          # Module-level constants such as paths
│   ├── main.py              # Main entry point
│   └── settings.py          # Environment configuration
├── frontend/                # Next.js frontend (started separately with pnpm dev)
├── mcp2tool/                # FastMCP to LangChain tool adapter
├── docker/                  # Legacy manual middleware deployment files
├── assets/                  # README logo and screenshots
├── docs/                    # Design docs and historical archive
├── tests/                   # pytest suite
├── .deepclaw/               # Runtime workspace: skills, charts, uploads, SQLite fallbacks
├── user_workspace/          # Per-user workspace dirs (opensandbox mode)
├── .env.example             # Environment variable template (do not commit .env)
├── .sandbox.toml            # OpenSandbox Server config (required in opensandbox mode)
├── deploy/                        # Compose files, environments, PostgreSQL and OpenResty
│   ├── deploy.sh                  # Deployment entry point (bash deploy/deploy.sh ...)
│   ├── docker-compose.app.yml     # Backend application
│   ├── docker-compose.middleware.yml # RustFS, PostgreSQL and OpenResty
│   ├── environments/              # local/dev/test/pro configuration and certificates
│   ├── openresty/                 # Gateway configuration
│   └── postgresql/                # PostgreSQL image and init scripts
├── Dockerfile                     # Main service image
├── Dockerfile.code-interpreter-rebuild  # OpenSandbox code interpreter image rebuild
└── pyproject.toml                 # Dependencies and optional extras
```

## System Architecture

```text
Browser  ·  Feishu  ·  DingTalk  ·  WeChat ClawBot
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ Edge gateway (deploy/openresty, optional)                         │
│                                                                   │
│   TLS termination · login/run rate limiting · 1G uploads ·         │
│   unbuffered SSE · WebSocket upgrade                              │
└───────────────────────────────────────────────────────────────────┘
                    │
                    ▼
        POST /api/agui/runs          Unified AG-UI entry, top-level agentId selects the agent
        GET  /api/agui/agents        Available agents
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ FastAPI app layer (deepclaw/web_backend)                          │
│                                                                   │
│   /api/auth/*       Auth: login, logout, users & roles             │
│                     (public registration disabled by default)     │
│   /api/auth/config  Registration and SSO switches (public)          │
│   /health           Internal liveness; public gateway probe /healthz│
│   /api/agui/*       AG-UI: runs, threads, SSE stream and replay    │
│   /api/agent/*      Skill management                               │
│   /api/rag/*        Knowledge bases and documents                  │
│   /api/channels/*   Channel bindings and sessions                  │
│   /api/runtime-config  Frontend runtime paths                      │
└───────────────────────────────────────────────────────────────────┘
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ Agent runtime                                                      │
│                                                                   │
│   AgentRegistry auto-discovery → AgentRuntimeCache caches per agent│
│     ├─ agent   General agent: tools / MCP / skills / charts / HITL │
│     └─ rag     Knowledge agent: RAGMiddleware retrieval & rewrite  │
│                                                                   │
│   LangGraph checkpoint + store hold state, memory and message times│
└───────────────────────────────────────────────────────────────────┘
                    │
                    ▼
┌───────────────────────────────────────────────────────────────────┐
│ Infrastructure                                                     │
│                                                                   │
│   PostgreSQL      State, events, metadata, pgvector (optional)     │
│   Elasticsearch   Vector + keyword retrieval (VECTOR_STORE_BACKEND)│
│   SQLite          Fallback when PostgreSQL is not configured       │
│   Docker          OpenSandbox containers (BACKEND_TYPE=opensandbox)    │
│   LLM gateway     Any OpenAI-compatible endpoint                   │
│   Phoenix         Distributed tracing (optional)                   │
└───────────────────────────────────────────────────────────────────┘
```

### Client Device Execution Architecture

Device support spans three layers: the browser/IM, the FastAPI server, and the Tauri/Rust desktop assistant. The browser never connects to the desktop directly; every command goes through the server-side task queue. The server only handles pairing, task queuing and state transitions, while the raw device credentials, file access, command execution and approvals stay on the local machine. Solid arrows show the main path of one `device_*` tool call; dotted arrows show heartbeat and installer/update checks.

```mermaid
flowchart TB
  subgraph CLIENT["Browser and IM"]
    WEB["My devices<br/>pairing code · device list · task records · revoke · download"]
    CHAT["Chat / IM<br/>state.device_id"]
  end

  subgraph SERVER["FastAPI server"]
    API["Device API<br/>/api/devices/*"]
    WS["Device WebSocket<br/>/api/devices/connect"]
    DS["DeviceStore<br/>pairing codes · connection lease · task queue"]
    MW["DeviceToolsMiddleware<br/>injects device_* tools"]
    AGENT["General agent<br/>LangGraph tool calls"]
    PKG["Installer / updates<br/>/api/devices/installer<br/>/api/devices/updates/*"]
  end

  DB[("Shared database<br/>PostgreSQL or .deepclaw/devices.db")]

  subgraph LOCAL["Tauri / Rust desktop assistant"]
    PAIR["Pairing<br/>one-time code → dd_ token → DPAPI / Secret Service"]
    RUNNER["Runner<br/>WSS · heartbeat · reconnect · revision"]
    JOURNAL["Journal (SQLite)<br/>task dedupe · event sequence · pending events"]
    PERM["Local policy<br/>master switch · roots · capabilities · approval mode"]
    EXEC["Executor<br/>read / write / command"]
    PANEL["React WebView UI<br/>permissions · approval · tasks"]
    UPD["Rust updater<br/>hourly check, install on click"]
  end

  WEB -->|"login token: pairing code / polling / cancel / revoke"| API
  PAIR -->|"POST /pairings/claim"| API
  PAIR --> RUNNER
  CHAT -->|"device_id for this run, empty disables"| AGENT
  AGENT --> MW
  MW -->|"1. check owner, online state, capabilities, then persist stable task ID"| DS
  API --> DS
  DS <--> DB
  DS -->|"2. poll unfinished tasks about every second"| WS
  WS -->|"3. execute / cancel"| RUNNER
  RUNNER -->|"4. persist locally first, then decide approval"| JOURNAL
  RUNNER --> PERM
  PERM -->|"request approval: confirm each time"| PANEL
  PANEL -->|"approve / reject"| RUNNER
  PERM -->|"full access: run automatically"| EXEC
  RUNNER -->|"run after approval"| EXEC
  EXEC -->|"5. output and terminal state"| JOURNAL
  JOURNAL -->|"6. resend unacked events by sequence"| RUNNER
  RUNNER -->|"task_event"| WS
  WS -->|"persist event + event_ack"| DS
  DS -->|"7. tool polls until terminal, returns ToolMessage"| MW
  WS -.->|"heartbeat lease, offline after 30s"| DS
  WEB -.->|"download installer / check release"| PKG
  UPD -.->|"check latest.yml"| PKG
```

1. **Pairing and credentials**: the web page issues a one-time code valid for five minutes (only its hash is stored). The desktop calls `POST /api/devices/pairings/claim` to exchange it for a `dd_` device token, then stores it with Windows DPAPI or the Linux Secret Service.
2. **Connection and presence**: the desktop opens `WSS /api/devices/connect`. An atomic database lease keeps one active connection per device; a heartbeat runs every 10 seconds, a device with no lease renewal for 30 seconds is offline, and a lost connection switches local access off. The web page refreshes device state every 10 seconds.
3. **Local policy**: the master switch is off by default and stays off after a restart. Authorized roots, capabilities (`files.read` / `files.write` / `command.run`) and the approval mode are controlled only on the local machine and reported with a monotonically increasing `revision`. Changing roots, capabilities or the switch cancels unfinished tasks from the previous revision.
4. **Tool injection**: `DeviceToolsMiddleware` injects `device_*` tools before each model call based on the trusted user, online/enabled state and the run's `device_id`. Unauthenticated requests, disabled devices, or a run with an explicitly empty `device_id` get no device tools; the model cannot fall back to executing the same path on the server.
5. **Tasks and events**: a stable task ID is derived from user, device, thread and tool-call ID. The desktop persists the task in local SQLite before approval or execution, and output plus terminal state are acknowledged by sequence. The server never moves a terminal task backwards, and reconnects do not replay already executed commands. Cancellation is persisted as intent first; a running process reports `cancelled` only after it actually exits. On client restart, unfinished tasks become `cancelled` or `uncertain` and are never retried automatically.
6. **Storage and distribution**: `devices`, `device_pairings` and `device_tasks` are three standalone tables stored with the metadata database in PostgreSQL or `.deepclaw/devices.db`. The Windows installer, Linux AppImage and `latest.yml` are served by read-only routes; the Windows desktop checks hourly and downloads only after the user clicks, while Linux updates via a re-downloaded package or the package manager.

See [client device execution](docs/local-devices.md) for the detailed permission boundary, approval modes and deployment guidance.

## Quick Start

### 1. Prerequisites

| Scenario | Requirements |
|----------|--------------|
| Run the backend | Python `>= 3.12`, `uv`, Docker / Docker Compose |
| Run the frontend | Node.js `>= 18`, `pnpm` |

### 2. Install dependencies

#### Option A: run from source with uv (recommended for development)

```bash
cp .env.example .env
uv sync --dev
```

Add optional capabilities as needed:

```bash
uv sync --dev --extra pdf           # Knowledge base ingestion (text to PDF and parsing)
uv sync --dev --extra docling       # Docling document parsing
uv sync --dev --extra elasticsearch # Elasticsearch vector store
uv sync --dev --extra web-fetch     # Crawl4AI web fetch
uv sync --dev --extra mem0          # Mem0 long-term memory
uv sync --dev --extra oracle        # Oracle DDL fetcher
uv sync --dev --extra opensandbox   # sandbox execution backend (OpenSandbox)
uv sync --dev --extra cubesandbox   # sandbox execution backend (CubeSandbox)
uv sync --dev --extra feishu        # Feishu long connection
uv sync --dev --extra phoenix       # Phoenix observability
uv sync --dev --extra object-storage # MinIO / S3 object storage
```

> Knowledge base uploads require the `pdf` extra. Without it the API returns
> `PDF 解析需要 PyMuPDF，请执行 uv sync --extra pdf 安装`.

#### Option B: install with pip (recommended for deployment, no source tree needed)

The project is configured as a standard Python package. The backend only serves the API and no longer
hosts static frontend pages; the frontend must be started separately with pnpm (see "Start the frontend" below).

```bash
python -m venv .venv            # an isolated virtual environment is recommended
pip install .                   # install from the current directory, or from a built wheel
pip install -e .                # development: editable install, Python changes apply immediately

pip install ".[pdf,elasticsearch]"   # optional extras, same names as the uv --extra values below
```

Installation also provides the `deepclaw` command, equivalent to `python -m deepclaw.main`:

```bash
deepclaw
```

Configuration loading is unchanged: put `.env` in the working directory (or any parent of it)
or inject environment variables. The runtime data directory is resolved in this order, and
`DEEPCLAW_HOME` always wins:

| Run mode | Data directory |
|------|------|
| Source checkout (repo root contains `pyproject.toml`) | `<repo>/.deepclaw` |
| pip install (package in `site-packages`) | `~/.deepclaw` |
| `DEEPCLAW_HOME` is set | `$DEEPCLAW_HOME` |

> The `opensandbox` execution mode additionally needs `.sandbox.toml`; the repository copy ships with
> the installed package, and the loader falls back to the same filename in the data directory.
### 3. Configure `.env`

Required values (everything else has a default):

```dotenv
OPENAI_API_BASE=http://localhost:8082/v1
OPENAI_API_KEY=your-api-key
CHAT_MODEL_NAME=qwen3
EMBEDDING_MODEL_NAME=qwen3-embedding
```

Configure storage and retrieval for your deployment:

```dotenv
# General chat only: PostgreSQL is optional; runs/threads/checkpoints/long-term memory use local SQLite and survive restarts.
# Knowledge bases / RAG need a vector store. Pick one:

# Option A: PostgreSQL + pgvector
DATABASE_URL=postgresql://admin:admin@localhost:5432/deepclaw
VECTOR_STORE_BACKEND=pgsql

# SQLite example (no PostgreSQL required): DATABASE_URL=sqlite:///D:/deepclaw-data/deepclaw.db

# Option B: Elasticsearch
# VECTOR_STORE_BACKEND=elasticsearch
# ES_URL=http://localhost:9200
# ES_URSR=elastic
# ES_PWD=elastic@2024

# Knowledge-base object storage: local by default, RustFS or MinIO is optional
OBJECT_STORAGE_PROVIDER=local
# LOCAL_STORAGE_ROOT=.deepclaw/workspace/object_storage
# OBJECT_STORAGE_PROVIDER=rustfs
# RUSTFS_ENDPOINT_URL=http://rustfs:9000
# RUSTFS_ACCESS_KEY=admin
# RUSTFS_SECRET_KEY=Talkweb2026
# Legacy MinIO configuration remains supported.
```

> Without `DATABASE_URL`, session state is persisted to local SQLite and survives single-instance restarts.
> Set a PostgreSQL `DATABASE_URL` to share sessions across multiple instances.

### 4. Start the main service (local mode)

Local mode and the container mode in the next section are mutually exclusive: both listen on `7869`, so do
not run them at the same time. Start from the single `main` entrypoint:

```bash
uv run python -m deepclaw.main
```

Once running:

- Backend API: `http://localhost:7869/`
- AG-UI runs: `POST /api/agui/runs`
- AG-UI agents: `GET /api/agui/agents`
- Channels API: `/api/channels/*`

Start the frontend separately; see "Start the frontend" below.

On first start, if `AUTH_ADMIN_USERNAME` / `AUTH_ADMIN_PASSWORD` are set and no admin exists yet, that admin
account is created automatically. Every business endpoint requires a valid login token;
anonymous requests get `401` and the frontend redirects to `/login`. Public registration is disabled by
default (`AUTH_ALLOW_REGISTRATION=false`); admins create accounts from user management. The code default for
`AUTH_ADMIN_PASSWORD` is empty, so deployments must set a strong value. Account creation, registration, and
password reset require at least 12 characters and three character classes, and reject common passwords,
sequential characters, excessive repetition, and passwords containing the username.

The gateway adds `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, and
`Content-Security-Policy-Report-Only`, and hides specific OpenResty/Next.js versions. CSP starts in report-only
mode until chat SSE, file previews, WebSockets, and the RustFS console are verified. Recording uses
`microphone=(self)`.

### 5. Deploy with the standard Compose workflow

`deploy/deploy.sh` owns the standard deployment. The backend image includes the exported frontend, RustFS stores files, PostgreSQL stores business data and vectors, and OpenResty is the single entry point. Environment files live under `deploy/environments/{local,dev,test,pro}`; no `.env` copy is required for Compose deployment.

```bash
cd frontend
pnpm build
cd ..
bash deploy/deploy.sh dev deploy
```

Common commands:

```bash
bash deploy/deploy.sh dev deploy app
bash deploy/deploy.sh dev deploy rustfs
bash deploy/deploy.sh dev deploy postgres
bash deploy/deploy.sh dev deploy gateway
bash deploy/deploy.sh dev deploy middleware
bash deploy/deploy.sh dev restart backend
bash deploy/deploy.sh dev ps
bash deploy/deploy.sh dev logs
bash deploy/deploy.sh dev down
```

Persistent data lives under `DATA_BASE_DIR` from `config.env`: backend data and application logs in `data/backend` and `logs/backend`, while PostgreSQL, RustFS, gateway config and gateway logs each get their own directory. Compose binds these directories through named volumes whose names carry a path suffix, so changing `DATA_BASE_DIR` never reuses a volume pointing at the old directory. The script creates missing directories, fixes ownership, and asks whether to migrate, use an empty directory, or abort when an old data mount is detected.

The development entry point is `http://127.0.0.1:8081/`. With `GATEWAY_HTTPS_ENABLED=false` (default) the gateway only listens on HTTP; set it to `true` and the script generates the HTTPS listener and requires `deepclaw.crt` and `deepclaw.key` under `GATEWAY_CERT_DIR`. The RustFS console is served from `/rustfs/`, and signed S3 requests are routed through the same gateway. The app, PostgreSQL and RustFS stay on the internal `deepclaw` Docker network without host port mappings.

Offline packages:

```bash
bash deploy/deploy.sh save app 1.0.0
bash deploy/deploy.sh save middleware 1.0.0
bash deploy/deploy.sh pro save all 1.0.0
```

See [Production Deployment and Database Migration](docs/生产发布与数据库迁移.md) for details.

### 6. Start OpenSandbox Server (optional, opensandbox mode only)

With `BACKEND_TYPE=opensandbox` you also need OpenSandbox Server and the images:

```bash
# Pull required images
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/code-interpreter:v1.1.0
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/execd:release-1.3.1
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/egress:release-1.3.1

# Start OpenSandbox Server (configure .sandbox.toml first)
uvx opensandbox-server@1.3.1 --config .sandbox.toml
```

### 7. Start the frontend

After the backend is running, start the frontend in another terminal:

```bash
cd frontend
pnpm install
pnpm dev
```

Frontend URL: `http://localhost:3000`. The dev server proxies `/api` and `/charts` requests to the backend at
`http://127.0.0.1:7869`; override it with `DEEPCLAW_DEV_BACKEND_ORIGIN`. The backend no longer hosts `frontend/out`,
so `pnpm build` is not required.

## API Endpoints

All business endpoints require login; without `Authorization: Bearer <token>` or with an invalid token,
requests get `401` and the frontend redirects to the login page. User-management endpoints and admin-only
scopes such as the full channel binding list require an admin role.

### Auth

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/auth/config` | Return registration and SSO switches (public) |
| `POST` | `/api/auth/register` | Register a regular user and return an access token (disabled when `AUTH_ALLOW_REGISTRATION=false`, which is the default) |
| `POST` | `/api/auth/login` | Username and password login; repeated failures temporarily lock the account |
| `POST` | `/api/auth/logout` | Revoke the current access token |
| `GET` | `/api/auth/me` | Return the current actor |
| `GET` | `/api/auth/sso/providers` | SSO providers shown on the login page (public) |
| `GET` | `/api/auth/sso/{code}/start` | Redirect to the IdP authorization endpoint (code + PKCE) |
| `GET` | `/api/auth/sso/{code}/callback` | IdP callback; validates and issues a local token |
| `GET` | `/api/auth/sso/config` | Admin: read SSO providers (secrets are masked) |
| `POST` | `/api/auth/sso/config` | Admin: create or update a provider |
| `POST` | `/api/auth/sso/config/delete` | Admin: delete a provider |
| `POST` | `/api/auth/sso/config/test` | Admin: test OIDC discovery connectivity |
| `GET` | `/api/auth/sso/config/callback-url` | Generate the redirect URI to register at the IdP |
| `POST` | `/api/auth/users/create` | Admin: create a user with a role |
| `POST` | `/api/auth/users/list` | Admin: list users |
| `POST` | `/api/auth/users/update-role` | Admin: change a user role |
| `POST` | `/api/auth/users/update-status` | Admin: enable or disable a user |
| `POST` | `/api/auth/users/update` | Admin: change a user's username or email |
| `POST` | `/api/auth/users/delete` | Admin: delete a user (cannot delete yourself or the last admin) |
| `POST` | `/api/auth/users/reset-password` | Admin: reset a user password |
| `GET` | `/api/auth/rbac/catalog/roles` | Role catalog with user counts and direct permissions |
| `POST` | `/api/auth/rbac/catalog/roles` | Create a custom role |
| `PATCH` | `/api/auth/rbac/catalog/roles/{role_id}` | Rename or re-describe a custom role |
| `DELETE` | `/api/auth/rbac/catalog/roles/{role_id}` | Delete an unused custom role |
| `PUT` | `/api/auth/rbac/catalog/roles/{role_id}/permissions` | Atomically replace role permissions |
| `GET` | `/api/auth/rbac/catalog/permissions` | Permission catalog shown in the UI |

Access tokens are server-side opaque tokens (`la_` prefix plus random bytes; only the SHA-256 hash is
stored) and expire after one day by default. Disabling a user or resetting a password revokes all of that
user's tokens immediately.

SSO uses the OIDC authorization code flow with PKCE; authlib handles state, nonce and id_token signature
verification. Provider configuration lives in the database and is managed under System Management →
Single Sign-On, taking effect immediately. First-time logins create an account when `SSO_AUTO_CREATE` is
enabled, and roles come from the configured claim mapping. With `SSO_ENABLED=false`, only local accounts
can sign in.

### Runtime config

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/runtime-config` | AG-UI runs and agents paths used by the frontend; requires login |

### AG-UI (unified Agent/RAG)

| Method | Path | Protocol | Purpose |
|--------|------|----------|---------|
| `GET` | `/api/agui/agents` | REST | List available agents; requires login |
| `POST` | `/api/agui/runs` | AG-UI | Create a run; select the agent with top-level `agentId` |
| `GET` | `/api/agui/runs/{run_id}/events` | AG-UI SSE | Replay or continue run events |
| `GET` | `/api/agui/runs/{run_id}` | REST | Run snapshot |
| `POST` | `/api/agui/runs/{run_id}/resume` | AG-UI | Resume an interrupted run |
| `POST` | `/api/agui/runs/{run_id}/cancel` | REST | Cancel a run |
| `GET` | `/api/agui/threads` | REST | List threads |
| `GET` | `/api/agui/threads/{thread_id}/runs` | REST | List runs in a thread |
| `GET` | `/api/agui/threads/{thread_id}/state` | REST | Thread graph state |
| `DELETE` | `/api/agui/threads/{thread_id}` | REST | Delete a thread |

### Agent management

| Method | Path | Protocol | Purpose |
|--------|------|----------|---------|
| `POST` | `/api/agent/skills/list` | REST | List skills |
| `POST` | `/api/agent/skills/upload` | REST | Upload a skill zip |
| `POST` | `/api/agent/skills/delete` | REST | Delete a skill |

### Knowledge base

| Method | Path | Protocol | Purpose |
|--------|------|----------|---------|
| `POST` | `/api/rag/knowledge-bases/list` | REST | Paginated knowledge base list |
| `POST` | `/api/rag/knowledge-bases/create` | REST | Create a knowledge base |
| `POST` | `/api/rag/knowledge-bases/detail` | REST | Knowledge base detail |
| `POST` | `/api/rag/knowledge-bases/update` | REST | Update a knowledge base |
| `POST` | `/api/rag/knowledge-bases/delete` | REST | Delete a knowledge base |
| `POST` | `/api/rag/knowledge-bases/bulk-delete` | REST | Bulk delete knowledge bases |
| `POST` | `/api/rag/knowledge-bases/documents/list` | REST | Paginated document list |
| `POST` | `/api/rag/knowledge-bases/documents/detail` | REST | Document chunk detail |
| `POST` | `/api/rag/knowledge-bases/documents/upload` | REST | Upload documents (returns 202; poll upload tasks) |
| `POST` | `/api/rag/knowledge-bases/documents/upload-tasks` | REST | Poll document upload task progress |
| `POST` | `/api/rag/knowledge-bases/documents/upload-tasks/retry` | REST | Re-queue a failed upload task |
| `POST` | `/api/rag/knowledge-bases/documents/upload-tasks/delete` | REST | Delete a failed upload task record |
| `POST` | `/api/rag/knowledge-bases/documents/update` | REST | Rename a document |
| `POST` | `/api/rag/knowledge-bases/documents/delete` | REST | Delete a document |
| `POST` | `/api/rag/knowledge-bases/documents/bulk-delete` | REST | Bulk delete documents |
| `POST` | `/api/rag/knowledge-bases/documents/chunks/update` | REST | Edit a chunk's text or toggle its enabled state |

### Channels

| Method | Path | Protocol | Purpose |
|--------|------|----------|---------|
| `GET` | `/api/channels/bindings` | REST | List channel bindings (`scope=my\|all`) |
| `POST` | `/api/channels/feishu/events` | REST | Feishu event entry |
| `POST` | `/api/channels/feishu/bindings` | REST | Create a Feishu binding |
| `DELETE` | `/api/channels/feishu/bindings/{binding_id}` | REST | Delete a Feishu binding |
| `POST` | `/api/channels/dingtalk/events` | REST | DingTalk event entry |
| `POST` | `/api/channels/weixin-clawbot/bindings` | REST | Create a WeChat ClawBot binding |
| `POST` | `/api/channels/weixin-clawbot/bindings/{binding_id}/qrcode` | REST | Refresh binding QR code |
| `GET` | `/api/channels/weixin-clawbot/bindings/{binding_id}/qrcode/status` | REST | Query binding QR code status |
| `DELETE` | `/api/channels/weixin-clawbot/bindings/{binding_id}` | REST | Delete a WeChat ClawBot binding |
| `POST` | `/api/channels/weixin-clawbot/poll` | REST | Poll pending WeChat ClawBot messages |
| `GET` | `/api/channels/jobs` | REST | List pending and failed messages (`scope=my\|all`) |
| `POST` | `/api/channels/jobs/{job_id}/actions` | REST | Redeliver existing results or close a manually reviewed failed task |
| `GET` | `/api/channels/sessions` | REST | List channel sessions |
| `PATCH` | `/api/channels/sessions/{session_id}` | REST | Update session reply mode |

## Usage Examples

Examples assume the service runs at `http://localhost:7869`. Every business request must send the
`Authorization: Bearer <token>` header; unauthenticated requests get `401`.

### Obtain an access token

```bash
TOKEN=$(curl -s -X POST http://localhost:7869/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"deepclaw","password":"Admin123456"}' \
  | python -c "import json,sys; print(json.load(sys.stdin)['token'])")
```

### General agent Q&A

`agentId` may be omitted to use the default `agent`. `threadId` scopes the conversation; reusing it
continues the same history.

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
      { "id": "msg-1", "role": "user", "content": "What is the weather in Shanghai tomorrow?" }
    ],
    "tools": [],
    "context": [],
    "forwardedProps": {}
  }'
```

The response is `202` with a run snapshot (`runId` / `threadId` / `agentId` / `status` / `lastEventId`).

### Subscribe to the event stream

```bash
curl -N http://localhost:7869/api/agui/runs/run-demo-1/events \
  -H "Authorization: Bearer $TOKEN" \
  -H "Last-Event-ID: run-demo-1:12"
```

Events are standard AG-UI events (`TEXT_MESSAGE_CONTENT`, `TOOL_CALL_START`, `TOOL_CALL_RESULT`, ...).
Passing `Last-Event-ID` replays from that sequence number so reconnects do not lose events.

### Resume an interrupt (human in the loop)

When a tool call requires approval the service reports the interrupt through `RUN_FINISHED.outcome`.
Resume the **same run** by putting the decision in the top-level `resume[]`:

```bash
curl -X POST http://localhost:7869/api/agui/runs/run-demo-1/resume \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "agentId": "agent",
    "threadId": "demo-thread",
    "runId": "run-demo-1",
    "messages": [
      { "id": "msg-1", "role": "user", "content": "Check the weather in Nanyang tomorrow" }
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

### Knowledge base Q&A

`index_names` is a list of `passage_index` values from knowledge base details, so several knowledge bases can be searched together:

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
      { "id": "msg-1", "role": "user", "content": "What is the core conclusion of this document?" }
    ],
    "tools": [],
    "context": [],
    "forwardedProps": {}
  }'
```

### Create a knowledge base and upload documents

```bash
# Create a knowledge base (the owner is derived server-side from the token)
curl -X POST http://localhost:7869/api/rag/knowledge-bases/create \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"user_id":"demo-user","name":"Product Docs","description":"Example knowledge base"}'

# Upload a document (requires uv sync --extra pdf)
curl -X POST http://localhost:7869/api/rag/knowledge-bases/documents/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "user_id=demo-user" \
  -F "knowledge_base_id=<knowledge_base_id>" \
  -F "files=@./product-intro.md"
```

### Query threads

```bash
curl http://localhost:7869/api/agui/threads -H "Authorization: Bearer $TOKEN"
curl http://localhost:7869/api/agui/threads/demo-thread/runs -H "Authorization: Bearer $TOKEN"
curl http://localhost:7869/api/agui/threads/demo-thread/state -H "Authorization: Bearer $TOKEN"
```

`/state` returns the LangGraph graph state plus `message_created_at`
(`messageId -> UTC ISO8601`) so the frontend can show each message's real timestamp.

## Configuration

### Required environment variables

| Variable | Description |
|----------|-------------|
| `OPENAI_API_BASE` | OpenAI-compatible LLM gateway URL |
| `OPENAI_API_KEY` | LLM gateway key |
| `CHAT_MODEL_NAME` | Chat model name |
| `EMBEDDING_MODEL_NAME` | Embedding model used for knowledge base ingestion and retrieval |

### Storage and retrieval

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | Unified SQLAlchemy database URL supporting PostgreSQL and SQLite. Defaults to `.deepclaw/deepclaw.db`; when set, runs/threads, checkpoints, long-term memory, auth, channels and knowledge base metadata share it |
| `DATABASE_SCHEMA` | Optional PostgreSQL schema, for example `app`; currently PostgreSQL-only |
| `DATABASE_MANAGED_MIGRATIONS` | Managed migration switch; currently PostgreSQL-only. Production uses `true`, development defaults to `false` and creates tables at startup |
| `DATABASE_AGENT_POOL_MIN_SIZE` | PostgreSQL-only LangGraph checkpointer/store pool minimum, default `2`; ignored by SQLite |
| `DATABASE_CHECKPOINTER_POOL_MAX_SIZE` | PostgreSQL-only checkpointer pool maximum, default `20`; ignored by SQLite |
| `DATABASE_STORE_POOL_MAX_SIZE` | PostgreSQL-only long-term-memory pool maximum, default `20`; ignored by SQLite |
| `DATABASE_AGENT_POOL_TIMEOUT_SECONDS` | PostgreSQL-only LangGraph pool acquire timeout, default `30` seconds; ignored by SQLite |
| `VECTOR_STORE_BACKEND` | Vector store backend: `sqlite` (default, single-file SQLite + sqlite-vec), `pgsql` (PostgreSQL + pgvector), `elasticsearch`, or `none` (knowledge base disabled) |
| `SQLITE_VECTOR_DB_PATH` | Database file used when `VECTOR_STORE_BACKEND=sqlite`; defaults to `.deepclaw/vector.db` |
| `ES_URL` | Elasticsearch URL when `VECTOR_STORE_BACKEND=elasticsearch` |
| `ES_URSR` / `ES_PWD` | Elasticsearch username and password |
| `OBJECT_STORAGE_PROVIDER` | Knowledge-base file storage: `local` (default), `minio`, or `rustfs` |
| `LOCAL_STORAGE_ROOT` | Local object-storage root, default `.deepclaw/workspace/object_storage`; paths are `root/bucket_name/file_path` |
| `MINIO_ENDPOINT_URL` / `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | Required for legacy `OBJECT_STORAGE_PROVIDER=minio` deployments |
| `RUSTFS_ENDPOINT_URL` / `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY` | Required when `OBJECT_STORAGE_PROVIDER=rustfs` |

### Minimal dependency mode (no middleware)

You do not need PostgreSQL, Elasticsearch, MinIO or Docker to run the service: disable the
vector store explicitly and everything else falls back to local SQLite files and a local
object-storage directory under `HOME_PATH`.

```dotenv
OPENAI_API_BASE=http://localhost:8082/v1
OPENAI_API_KEY=your-api-key
CHAT_MODEL_NAME=qwen3

# Disable the vector store; otherwise pgsql/elasticsearch without a URL fails startup
VECTOR_STORE_BACKEND=sqlite
BACKEND_TYPE=local_shell
```

| Capability | Without middleware |
|------|------|
| Chat, tool calls, charts, skills, MCP | Available |
| Authentication, RBAC, user management | Available (`.deepclaw/auth.db` + `.deepclaw/rbac.db`) |
| Channel bindings, device pairing, cron jobs | Available (one SQLite file each) |
| Chat history and threads | Available (`.deepclaw/deepclaw.db`, including checkpoints and long-term memory, persisted across restarts; use a PostgreSQL `DATABASE_URL` for multi-instance sharing) |
| Knowledge base / RAG | Available; vectors and chunks live in `.deepclaw/vector.db` |
| Sandbox-isolated execution | Unavailable; requires OpenSandbox (`BACKEND_TYPE=opensandbox`) |

> Single-instance local runs already persist chat history by default, with no PostgreSQL required;
> point `DATABASE_URL` at PostgreSQL when multiple instances need to share session state.
### Model management

Administrators can open Agent management from the sidebar to choose the default light or deep mode for new conversations and configure the `BACKEND_TYPE` execution backend. Settings are stored in the shared metadata database; existing conversations keep their creation-time mode, while later agent runs use the new backend.

After signing in as an administrator, open Model management from the sidebar to change the OpenAI-compatible gateway, API key, chat model, embedding model and context window. The configuration is saved under the runtime data directory; API keys are only returned in masked form. Saving clears the agent runtime cache so new requests use the updated configuration.

### Common optional environment variables

| Variable | Description |
|----------|-------------|
| `HOST` / `PORT` | Listen address and port, defaults to `0.0.0.0:7869` |
| `BACKEND_TYPE` | Initial execution backend: `local_shell` (default) / `store` / `opensandbox` / `cube_sandbox`; maintained in Agent management after initialization |
| `AGENT_RUNTIME_MODE` | Initial default mode for new conversations: `standard` (light, default) / `deep`; maintained in Agent management after initialization |
| `OPEN_SANDBOX_CODE_INTERPRETER_IMAGE` | Sandbox code interpreter image (default `sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/code-interpreter:v1.1.0`) |
| `TAVILY_API_KEY` | Enables the web search tool |
| `USE_TOOL_SEARCH` | Enables deferred tool search |
| `USE_COPILOTKIT` | Enables the CopilotKit middleware |
| `MCP_CONFIG` | Default MCP server configuration (JSON) |
| `PHOENIX_COLLECTOR_ENDPOINT` | Enables Phoenix tracing |
| `AUTH_ADMIN_USERNAME` / `AUTH_ADMIN_PASSWORD` | Admin account bootstrapped on first start; the code default password is empty and deployments must set a strong value |
| `CORS_ALLOW_ORIGINS` | Comma-separated allowed origins; defaults to `*` with browser credentials disabled |
| `AUTH_TOKEN_EXPIRE_DAYS` | Access token lifetime in days, default `1` |
| `AUTH_ALLOW_REGISTRATION` | Enable public registration; default `false`, accounts are created by admins |
| `AUTH_LOGIN_MAX_ATTEMPTS` | Consecutive login failures before the account is locked, default `5` |
| `AUTH_LOGIN_LOCK_MINUTES` | Lock duration in minutes after too many failures, default `15` |
| `SSO_ENABLED` | Enable OIDC single sign-on; default `false` |
| `SSO_STATE_SECRET` | Session and state signing secret; required and at least 32 characters when SSO is enabled |
| `SSO_AUTO_CREATE` | Create an account on first SSO login; default `true` |
| `SSO_DEFAULT_ROLE` | Local role used when no role mapping matches; default `user` |
| `SSO_REDIRECT_BASE` | Public base URL used for callback and login redirects; empty uses the current request URL |
| `SSO_PROVIDERS_SEED` | Optional JSON used only to seed providers on first start; the database is authoritative afterwards |
| `SYSTEM_LOG_DIR` | Structured and raw console log directory; defaults to `<DEEPHOME>/logs/backend` |
| `SYSTEM_LOG_RETENTION_DAYS` | Structured log retention in days; default `15` |
| `AGUI_RUN_RETENTION_SECONDS` | Run and event retention, default `3600` |
| `AGUI_THREAD_RETENTION_SECONDS` | Thread index retention; `0` means no automatic expiry |
| `AGUI_RUN_MAX_EVENTS` | Max events per run, default `2000` |
| `AGUI_RUN_CLEANUP_INTERVAL_SECONDS` | Expired-record cleanup interval, default `60` |
| `AGUI_RUN_POLL_INTERVAL_SECONDS` | Fallback event stream poll interval (PostgreSQL deployments are woken by NOTIFY), default `0.5` |
| `CHART_PUBLIC_URL` | Public URL prefix for charts; empty returns a relative `/charts/xxx.png` |
| `CHART_RETENTION_HOURS` / `CHART_MAX_FILES` | Chart file retention and count limits |
| `CHANNEL_AGENT_API_URL` | Full URL channels use to reach the agent; when empty the current service's `/api/agui/runs` is used |
| `CHANNEL_AGENT_CONNECT_TIMEOUT_SECONDS` | Agent connection timeout; defaults to 10 seconds |
| `CHANNEL_AGENT_READ_TIMEOUT_SECONDS` | SSE read timeout; defaults to 90 seconds |
| `CHANNEL_AGENT_STREAM_RETRIES` | SSE reconnection retries; defaults to 3 and resumes the same Run |
| `WEIXIN_CLAWBOT_*` | WeChat ClawBot settings |

## Sandbox Mode (Multi-User Work Isolation)

With `BACKEND_TYPE=opensandbox`, DeepClaw uses [OpenSandbox](https://github.com/opensandbox/opensandbox) to give
each user a dedicated Docker container as the execution environment.

### Isolation mechanism

| Dimension | Description |
|-----------|-------------|
| Container | Each user gets a dedicated OpenSandbox container; processes and filesystem are fully isolated |
| Workspace | Each user's workspace maps to `user_workspace/{user_id}/.deepclaw/` via a Docker bind mount |
| Skills | The private skills directory (`/.deepclaw/workspace/skills`) is mounted per user while shared skills (`/workspace/skills`) stay common |
| History | Conversation history is written to a per-user `conversation_history` directory |
| Lifecycle | After each agent execution `OpenSandboxKillMiddleware` kills the user's sandbox and cleans up state |

### Execution flow

1. The agent reads the global execution backend from the metadata database. Initial startup falls back to `BACKEND_TYPE` and loads the `OpenSandbox` backend when it is `opensandbox`.
2. On first execution `get_sandbox()` creates a sandbox for the current `user_id` and persists `sandbox_id` in the runtime store.
3. Later executions reuse the existing sandbox by reconnecting with `sandbox_id`.
4. Inside the sandbox the agent can execute commands (`execute`), read/write files (`write`/`read`), edit files (`edit`) and upload/download files (`upload_files`/`download_files`).
5. When execution finishes, `OpenSandboxKillMiddleware.after_agent` kills the sandbox and removes the store record.

### Prerequisites

- Docker
- OpenSandbox Server running (see step 6 above)
- A valid `.sandbox.toml` (a sample ships with the repo)
- Install the extra: `uv sync --dev --extra opensandbox`

### Configuration file `.sandbox.toml`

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

`allowed_host_paths` must contain the absolute path to the project root, otherwise the bind mount is rejected.

### CubeSandbox mode (optional)

With `BACKEND_TYPE=cube_sandbox`, DeepClaw uses CubeSandbox's E2B-compatible API to create one MicroVM per user. Compared with OpenSandbox containers, each sandbox has its own kernel and lower resource overhead.

Requirements:

- A reachable CubeSandbox server (Linux x86_64 with KVM/PVM, API port `3000` by default)
- A template created in CubeSandbox; keep its `template_id`
- Install the extra: `uv sync --dev --extra cubesandbox`

Recommended environment variables:

```bash
BACKEND_TYPE=cube_sandbox
CUBE_SANDBOX_API_URL=http://127.0.0.1:3000
CUBE_SANDBOX_API_KEY=e2b_000000
CUBE_SANDBOX_TEMPLATE=<your-template-id>

# Optional
CUBE_SANDBOX_TIMEOUT_SECONDS=1800
CUBE_SANDBOX_COMMAND_TIMEOUT_SECONDS=600
CUBE_SANDBOX_USE_VOLUMES=true
```

Isolation:

- Each user gets a dedicated sandbox with separate `/.deepclaw` and `/conversation_history` volumes
- Shared skills are copied into each user's own `/shared_workspace`; no writable cross-user mount is created
- `CubeSandboxKillMiddleware` reclaims the sandbox after each agent run while volumes keep user files
- If the CubeSandbox version does not support volumes, set `CUBE_SANDBOX_USE_VOLUMES=false`; sandboxes remain isolated, but files are not retained after reclamation

For self-signed HTTPS, set `SSL_CERT_FILE` to the mkcert CA as described by CubeSandbox.

## Notes

- Frontend and backend are separated: the backend only serves the API and no longer mounts `frontend/out`; start the frontend with `cd frontend && pnpm dev`.
- The default workspace is `.deepclaw/workspace`, holding skill packages, charts and uploaded source files.
- Without `DATABASE_URL`, auth, channels, knowledge base, Run/Thread, LangGraph checkpoints and long-term memory use
  `.deepclaw/deepclaw.db`.
  **Single-instance session history survives restarts**; PostgreSQL is still required for multi-instance sharing.
- Requests without a token get `401`; all business endpoints require login, while user management
  additionally requires an admin role.
- All database access goes through SQLModel async sessions; do not introduce synchronous database calls in
  the web layer.
- Sandbox mode (`BACKEND_TYPE=opensandbox`) requires OpenSandbox Server and a valid `.sandbox.toml`; see the Sandbox Mode section above.
- CubeSandbox mode (`BACKEND_TYPE=cube_sandbox`) requires a reachable CubeSandbox server and `CUBE_SANDBOX_TEMPLATE`; install the extra with `uv sync --dev --extra cubesandbox`.
- Adding an agent needs no web routing changes: define an `Agent` subclass in
  `deepclaw/agents/<name>/agent.py` and it is discovered automatically. The frontend reads
  `GET /api/agui/agents` and calls it with the top-level `agentId`.
- `CronMiddleware` provides cron tools, but it is not enabled by default; add it explicitly to the agent's
  middleware list when needed.
- `.env` contains secrets and must not be committed to Git; the repository only keeps `.env.example`.

## License

Apache-2.0

Channel management also displays pending and failed messages, supports redelivery of existing results, and lets users close abnormal tasks after manual review. See [channel reliability and recovery (Chinese)](docs/channel-reliability.md).
