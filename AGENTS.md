# AGENTS.md

本文档面向仓库协作代理与开发者。全文分两部分：

- **第一部分 通用协作规范**：与具体仓库、技术栈无关，可整段复制到其它项目（复制时按需替换示例路径与命令）。
- **第二部分 本仓库专属**：项目定位、代码结构、启动方式、环境变量与产品级交互要求。

两部分合起来记录当前仓库的真实结构、改动边界与最小验证要求；`README.md` 面向外部使用者，这里不重复写外部上手说明。

# 第一部分：通用协作规范

## 代码探索约定

- 优先使用 `codegraph` CLI 探索代码，能大幅加快文件定位并节约 token：
  - 开工前执行一次 `codegraph sync`；改完代码后再 `sync` 一次，让索引跟上本次改动
  - `codegraph explore <描述>`：按语义定位相关模块与调用路径
  - `codegraph node <符号>`：查看符号定义、调用方与被调用方
  - `codegraph callers/callees/impact <符号>`：评估改动影响面
- 不强制 `codegraph index --force`：只有 `sync` 报错或索引损坏（例如 `disk I/O error`）时才重建；索引同步失败只说明原因，不阻塞主任务交付。
- 精确字符串、文案或配置键搜索仍使用 `rg` / Grep，codegraph 不擅长字面匹配。
- 当前环境未提供 `codegraph_explore` MCP 工具，统一通过 CLI 调用。

## 工作方式

- 实现过程中不要逐项播报进度；只在关键节点、遇到阻塞或需要用户决策时简短更新，完成后集中报告结果与验证情况。
- 只改任务直接相关的代码，不做顺手重构。
- 未经用户明确要求，不要执行 `git add`、`git commit`、`git amend`。
- 输出文档必须是中文。

## 文档体系

- `AGENTS.md` 只记“以后必须怎么做”和“还没做什么”：口径、约定、禁令、接口与字段规格、待办指针。已解决的问题、修复过程、实测过程不进本文件，归 `docs/历史决策与踩坑.md` 或 Git 提交信息；“为什么这么设计”只保留一句结论式理由。
- 待办唯一落点：`docs/待办事项.md`。任何未完成功能、已知缺口、后续优化都必须登记到该文件，每条包含编号、状态、前因后果、功能作用、现状（文件 / 函数 / 表 / 接口）、缺口与最小设计、已完成、未完成、验收标准、影响范围、关联文档；`AGENTS.md` 只留「编号 + 一句话 + 未获明确授权前不要开工」的指针，不展开细节。
- 用户说“先不做 / 后面再做 / 先记录一下”时：当次不动代码，也不许只回一句“已记录”；当次把外部口径（结论 + 出处）、我们的现状、缺口与最小设计、验收标准写进 `docs/待办事项.md`，并在 `AGENTS.md` 登记一条指针。
- 文档职责分开：行为约定与工程边界写 `AGENTS.md`；修复过程、实测过程与历史决策写 `docs/历史决策与踩坑.md`；提交历史以 Git 为准。三处不互相复制过程细节。
- `AGENTS.md` 分两部分维护：可迁移到其它项目的通用规范放第一部分，仓库专属内容放第二部分；新增规则先判断归属再落笔，不要把项目专属路径或命令写进第一部分。
- 整理或迁移文档时必须逐条保留既有规则，不得在重排中静默删减；改完要对照原文逐条核对一遍，确认没有内容丢失。

## 智能体接入排查

- MCP 连接失败时，在发起请求的后端进程或容器内依次验证 DNS、TCP、TLS、HTTP 鉴权、MCP 初始化和 `tools/list`。公网域名映射回同一宿主机时，核对实际解析地址与网关的 NAT 回流。内网入口使用自签名证书时，分别核对证书信任链与域名或 IP 的 SAN。
- 远程 MCP 服务的「校验 TLS 证书」开关对应单个服务配置中的 JSON 布尔字段 `verify_ssl`。`true` 验证证书信任链、有效期及 URL 中域名或 IP 与证书 SAN 的匹配关系；`false` 跳过证书校验，HTTPS 仍加密，但客户端无法确认服务端身份。本仓库缺省为 `false`。
- 遇到 `CERTIFICATE_VERIFY_FAILED`，核对证书有效期、服务端提供的证书链、HTTP 客户端使用的 CA 信任库和 SAN。生产环境使用受信任证书并显式设置 `"verify_ssl": true`；已确认身份的内网自签名服务可临时按服务设为 `false`，长期接入应让客户端信任对应证书或签发 CA 后恢复校验。连接超时排查 DNS、路由和端口，收到 `401` / `403` 检查凭据和权限。
- 表单、单服务 JSON、批量 JSON 和服务端配置都应保留 `verify_ssl`，并把它传给真正建立连接的 HTTP 客户端。接入或替换 MCP 客户端后，分别验证 Streamable HTTP 和 SSE 的工具预览与智能体实际调用：受信任证书开启校验时能列出工具，不受信任的自签名证书开启时拒绝、关闭时能列出工具。排查输出应脱敏 `Authorization` 等请求头。

## 验证纪律

- 按改动范围选最贴近的一档，够用就停；只有动到跨层契约（schema / 存储 / 对外接口）、或一次改多个互不相干的模块时，才升级到全量：
  - 文档改动：不跑构建，但必须基于最新代码核对关键事实（路由、配置键、路径）。
  - 文案 / 样式 / 页面结构：页面实测一次。
  - 纯函数或单模块：跑对应测试文件 + lint。
  - 跨层契约或多模块：全量测试 + lint + build。
- 前后端测试都必须并行执行，不要为了“稳妥”改成串行；结果以并行那一次为准，单一用例抖动时只把那个文件单独重跑确认（Node test runner 默认按测试文件并行）。
- 验证实例使用独立端口（例如 3100），不得占用或杀掉用户正在使用的 3000 端口；用完关闭。
- 不要新增仅校验日志输出内容的测试用例；日志无需专门测试。

## 通用开发约束

- 所有新写的函数 / 方法都必须带中文 docstring（功能说明 + Args 每行），禁止 `"""...""" ...` 同一行。
- 字段、变量、参数和函数名统一使用 `snake_case`；对外 JSON 需要 `camelCase` 时通过 Pydantic alias 等序列化别名映射，不直接把内部字段命名为 camelCase。
- schema 类名必须通过后缀区分请求与响应：请求模型以 `Request` 结尾，响应模型以 `Response` 结尾；嵌套响应模型同样遵守。
- 导入统一使用绝对导入，禁止使用 `from .`、`from ..` 等相对导入。
- 数据库操作使用 ORM / 官方异步 API，禁止在业务代码里散落原生 SQL；迁移、数据库专有索引与“执行用户 SQL”的工作台是允许的例外，并要在文件里写明原因。
- 迁移必须幂等：启动时会重复执行的迁移中，数据回填、删列、改约束必须挂在“表 / 列是否存在”的检查上；迁移失败会直接导致服务启动失败。
- 外部存储与中间件必须走中间层：业务代码只依赖抽象契约与统一创建入口（如 `RunStore`、`ObjectStorage`），禁止 import 具体实现内部文件；换后端只新增适配器并在注册表登记一行。领域层不直接落库或写文件，持久化与副作用留在 Web / 适配器层。
- 权限守卫一处声明、一处执行：路由在依赖或统一包装层声明权限点，业务处理函数内不重复手写鉴权；公开路由名单只保留一处来源，新增路由必须能被覆盖测试扫到，公开接口必须显式登记并写清理由。
- 优先采用成熟、稳定、维护活跃的开源库解决问题，不为相同能力重复造轮子；协议解析、加密签名、鉴权、迁移等基础能力使用社区标准实现（如 OIDC 使用 `authlib`，数据库迁移使用 Alembic，权限策略使用 Casbin）。新增运行期依赖同步 `pyproject.toml`，并说明现有依赖为什么不够用。
- 包结构调整或代码结构变化后，必须同步更新 `AGENTS.md` 的「当前代码结构」。
- 代码改动使文档中已记录的事实（路由、接口、环境变量、默认值、数据表、目录结构）失效时，必须在同一次改动中同步更新对应段落；纯实现修复不追加记录。
- Python 项目测试统一使用 `pytest`，不要引入 `unittest` 风格测试。

## 协作方式

- 执行主任务过程中，如果用户又提出与主任务独立、不冲突的任务，默认派给子智能体并行执行，主线不放下手上的活。
- 判据是文件与关注点都不重叠：子任务要自己拥有一组文件；会编辑同一份文件的只能排队做。
- 派活时说清三件事：交付物（哪几个文件）、验证命令、不许提交（提交始终由用户执行）。
- 不拆：同一份文件的连续改动、需要全局状态的编排，以及对主任务改动的验证（验证必须由改代码的人做）。

## 通用前端约定

- 能抽成通用组件的必须抽成组件；同一个视觉结构、交互行为或状态管理出现两次以上时，不允许继续复制粘贴。
- 优先复用仓库已有组件、已有工具函数和成熟开源组件；禁止为相同能力重复造轮子。
- 页面级组件只负责编排和状态流，不承载大段可独立展示的 UI；可独立展示的卡片、面板、弹窗、列表项、表单块必须拆成组件。
- 复杂状态和副作用应优先抽成自定义 Hook；纯数据转换、格式化、校验应抽成 `utils` 函数，不与 JSX 混写。
- 新组件必须有明确职责和最小输入；能通过 props 组合的，不要直接依赖父组件内部状态。
- 拆分后必须保持原有行为、样式和可访问性；不得以“重构”为名改变业务语义。
- 存量代码中不符合上述要求的，必须同步整改；整改范围以当前模块和相关复用面为准，不允许只对新代码执行规范。

# 第二部分：本仓库专属

## 项目定位

这是一个统一的智能体服务仓库，后端通过 FastAPI 暴露三类能力：

- `Agent`：通用智能体、工具调用、MCP 配置、技能管理
- `RAG`：知识库管理、图检索和独立 RAG 问答
- `Channels`：飞书、钉钉、企业微信智能机器人、微信 ClawBot 渠道接入与会话管理

前端是一个独立的 Next.js 应用，构建后由后端静态托管。

## 当前代码结构

### Web 应用层

- `deepclaw/web_backend/app.py`
  当前 FastAPI 官方装配入口。负责：
  - 创建 `FastAPI` 应用并挂载模块级 `auth`、`auth/sso`、`rbac`、`agui`、`channels`、`skills`、`knowledge_bases`、`devices`、`models`、`mcp`、`schedules`、`files`、`system_logs`、`system_analytics`、`chat_feedback` 与 runtime-config 路由
  - 按 `CORS_ALLOW_ORIGINS` 注册 CORS（默认 `*`，通配模式关闭浏览器凭据）、`ApiLogMiddleware`（日志采集）与 `SessionMiddleware`（SSO state/PKCE 会话）
  - 注册业务异常处理器
  - 注册图表静态读取路由 `/api/charts/{file_name}`（图表工具返回 `/api/charts/<文件名>` 相对地址，只转发 `/api/` 的外层反代也能取图；不再挂载 `/charts`，外部反代无需额外转发该前缀）
  - 通过 `lifespan.app_lifespan` 交给启动/关闭生命周期

- `deepclaw/web_backend/lifespan.py`
  应用生命周期入口。负责：
  - 启动前 `validate_runtime_settings()` 配置快速失败校验
  - 启动完成前预热 tokenizer；Docker 在联网构建阶段将 `cl100k_base`、`o200k_base` 写入 `TIKTOKEN_CACHE_DIR=/opt/tiktoken-cache` 并随镜像发布，离线运行时不下载编码文件。智能体日志记录开始、首事件和完成耗时，MCP 加载日志记录实际耗时。
  - checkpointer 与 store 初始化
  - `AgentRegistry` 发现、RunStore 初始化与 Thread 回填
  - `AgentRuntimeCache` 图预热
  - 前端静态资源挂载、可观测性初始化、管理员账号自举、知识库 worker 启停
  - 渠道 runtime 生命周期接入与关闭清理

- `deepclaw/web_backend/postgres_migrate.py`
  生产迁移和版本核对入口。`migrations/versions/` 保存 Alembic revision，管理生产业务元数据与 LangGraph 表。新版本通过新增 revision 交付结构和数据变化。发布入口为 `deploy/deploy.sh`，见 `docs/生产发布与数据库迁移.md`。开发默认仍在启动时建表；`DATABASE_MANAGED_MIGRATIONS=true` 时各存储跳过运行时建表，只核对已迁移版本。
- `deepclaw/web_backend/db.py`
  Web 侧统一异步数据库辅助入口。负责：
  - 同步/异步数据库 URL 转换
  - `auth` / `rbac` / `channels` / `devices` / `knowledge_bases` 默认元数据数据库选择
  - 统一使用 `DATABASE_URL`（SQLAlchemy URL）选择 PostgreSQL 或 SQLite；未配置时默认使用 `DEEPCLAW_HOME/deepclaw.db`。SQLite URL 直接指定数据库文件，Run/Thread、业务元数据、LangGraph 检查点与长期记忆统一落该文件。
  - `sqlite_migration.py` 在 SQLite 模式启动时将历史分库中身份、策略、设备、渠道、知识库、旧 cron 表与旧 `agent_state.db` 检查点/Store 数据一次性迁入统一库，并移除旧版四字段空 `checkpoints` 镜像表。向量索引仍使用 `SQLITE_VECTOR_DB_PATH`。
  - LangGraph 检查点与长期记忆按数据库类型选择官方适配器：PostgreSQL 使用独立连接池，默认最小 2、最大各 20、等待上限 30 秒，分别由 `DATABASE_AGENT_POOL_MIN_SIZE`、`DATABASE_CHECKPOINTER_POOL_MAX_SIZE`、`DATABASE_STORE_POOL_MAX_SIZE` 和 `DATABASE_AGENT_POOL_TIMEOUT_SECONDS` 调整；SQLite 使用 `AsyncSqliteSaver` / `AsyncSqliteStore` 并复用 `DATABASE_URL` 指向的同一数据库文件，连接数参数不生效。`DATABASE_SCHEMA` 与 `DATABASE_MANAGED_MIGRATIONS` 当前仅支持 PostgreSQL；旧 `PG_*` 环境变量名可兼容读取。`close_agent_env()` 负责关闭连接。PostgreSQL 连接设置 `application_name`，运行失败日志记录原始错误、稳定错误码、耗时、线程、智能体和连接池状态。

- `deepclaw/web_backend/common/agui_runs.py`
  AG-UI Run 公共执行逻辑、统一 Runs 路径解析、渠道 Agent URL 与 runtime-config 路由。
- `deepclaw/web_backend/common/agui_schemas.py`
  AG-UI HTTP 协议模型，当前包含 `AgUiRunRequest`、`RunSnapshotResponse` 与 Thread/Agent 响应模型。
- `deepclaw/web_backend/mcp_router.py` / `mcp_store.py` 提供全局 MCP 配置与工具清单预览。服务配置和总开关保存在统一元数据数据库的 `mcp_global_config` 单行表中，首次启动用 `MCP_CONFIG` 播种；`GET/PUT /api/mcp/config` 和工具预览要求 `/agent/tools/mcp` 的 `manage` 权限，只有管理员可读写。聊天调用要求 `use` 权限，所有具备该权限的账号由 `MCPMiddleware` 直接读取服务端全局配置，浏览器不再提交或持久化 MCP 配置；旧 localStorage 配置仅由管理员页面提示迁移一次。MCP 管理页通过 `McpServerEditor.tsx` 新增、编辑和测试服务，支持表单、单服务 JSON 和批量编辑。工具预览保留内网和回环 MCP，但在连接前阻断链路本地、常见云元数据地址、组播和未指定地址，并固定解析 IP、禁止重定向。智能体每轮按全局配置校验会话工具缓存。MCP 客户端统一经 `mcp2tool` 使用 FastMCP 4.2，底层依赖官方 `mcp 2.x`；不要直接使用已归档的 `langchain-mcp-adapters` 或 `langchain.mcp.MCPAdapter`，工具调用仍需保留 `_meta` 和按 `tool_call_id` 绑定的进度回调。
- `deepclaw/web_backend/agent_config_store.py` / `agent_config_router.py` / `agent_config_schemas.py` 提供全局智能体配置。`agent_global_config` 单行表保存 `backend_type`、新对话默认 `runtime_mode` 和并发版本；首次初始化沿用部署环境 `BACKEND_TYPE` 与 `AGENT_RUNTIME_MODE`，之后以数据库为准。`GET/PUT /api/agent/config` 要求 `/api/agent/config` 的 `manage` 权限；前端「智能体管理」页面维护这两项设置。`/api/runtime-config` 同时返回当前配置，供聊天页决定新会话默认模式。已有 Thread 固定创建时模式，新 Thread 使用全局默认；RAG 等仅支持轻量的智能体自动回退 `standard`。历史遗留的不兼容 Thread 运行模式会在列表、状态读取和再次发送消息时自动修复并持久化为 `standard`。
- `deepclaw/agent_registry.py`
  统一 Agent 基类与自动发现入口。定义 `Agent` 与 `AgentRegistry`，扫描 `deepclaw.agents.*.agent` 模块并校验 `agent_id`、默认智能体和 `build_agent` 构建入口。
- `deepclaw/web_backend/agui/runtime.py`
  AG-UI 智能体运行时缓存，按应用、智能体、运行模式和 `backend_type` 缓存图与 Run 管理器；后端切换后后续运行使用对应图。
- `deepclaw/web_backend/agui/router.py`
  模块级统一 AG-UI 路由器，提供 `/api/agui/agents`、`/api/agui/runs/*`、`/api/agui/threads/*`。
  `GET /api/agui/models` 返回聊天模型选项和默认项，聊天请求可通过 `model_id` 选择本轮回答模型。`/api/agui/agents`、`/api/agui/models` 和 `/api/runtime-config` 必须经过 `get_current_actor`：系统不提供游客访问，未携带有效令牌时返回 401。图片随 AG-UI 用户消息提交，支持 PNG、JPEG、WebP，单张最多 5 MB，每轮最多 4 张且合计最多 10 MB。图片保留在会话记录中，供后续追问使用。

- `deepclaw/web_backend/agent/run_manager.py`
  基于 `RunStore` 的 Run 管理器，负责 Run 执行、`Last-Event-ID` 重放、恢复、取消与事件流编排。每次执行前会把当前用户身份写入 LangGraph config 的 `configurable["langgraph_auth_user"]`：LangGraph 只有在该键存在时才构造 `Runtime.server_info`，Store 的 `filesystem` 命名空间才能按用户隔离；同时（全局智能体配置的 `backend_type=store` 时）在启动图之前调用 `sync_skills_store()` 把本地技能同步进该用户命名空间，避免依赖中间件顺序。
- `deepclaw/web_backend/agent/run_store.py`
  Run/Thread 存储抽象层，定义 Thread owner、按 Thread 查询 Run、Run 状态、事件追加/重放、过期清理和订阅接口；Run/事件按 `AGUI_RUN_RETENTION_SECONDS` 清理，Thread 索引默认不自动过期。默认通过 `create_run_store()` 创建 `SqlRunStore`：配置 PostgreSQL 时连接 PostgreSQL，否则连接统一业务元数据 SQLite，重启后 Run/Thread 索引仍保留；`InMemoryRunStore` 仅供测试或显式注入。启动时会从 LangGraph checkpoint 回填缺失的 Thread 索引；后续可新增 Redis 实现。
  `SqlRunStore.append_events()` 用单条 `UPDATE ... RETURNING` 分配事件序号后批量插入，并在同一事务内 `pg_notify`：提交才投递、回滚不投递。`_RunNotifyBus` 用独立于连接池的专用 asyncpg 连接 `LISTEN`，把唤醒事件分发到订阅等待者，因此多实例部署下订阅端不再等轮询；`AGUI_RUN_POLL_INTERVAL_SECONDS` 只是通知丢失或 `SqlRunStore` 的 SQLite 模式（无跨进程通知通道）下的兜底；`InMemoryRunStore` 直接推送到订阅队列，不经过轮询。`subscribe()` 每轮在同一个会话内同时读取 Run 状态与新事件，避免终态与事件可见性错位。

- `deepclaw/background_tasks/` / `deepclaw/web_backend/background_tasks/` / `deepclaw/middleware/background_tasks.py`
  DeepClaw 原生后台任务运行时与 LangChain 适配层：领域层只定义任务状态、结果和存储/调度契约，Web 层提供 `background_tasks` 表（迁移 `0015_background_tasks`）、持久化存储、进程内运行器和任务 API。`BackgroundTaskMiddleware` 在深度模式给可后台工具的模型可见 schema 增加 `execution_mode`（普通工具默认 `sync`，`task` 默认 `async`），拦截 `async` 调用并立即返回 `task_id`；`task` 通过 DeepAgents 的通用 `SubAgentMiddleware` 在后台执行，不再接入 `deepagents.middleware.async_subagents` 或内部 Agent Protocol，旧迁移 `0014_async_subagents` 仅保留历史链路。`ask_user`、`tool_search`、设备工具和控制工具保持同步；`check_background_task` / `list_background_tasks` / `cancel_background_task` 供模型查询与取消。后台结果持久化在当前父 Thread 下，父 run 在 `abefore_model` 领取终态任务并注入带 `source=background_task` metadata 的 `HumanMessage`；`aafter_model` 在当前 Thread 仍有未终态后台任务时阻塞主代理收尾，任务全部结束后领取通知并 `jump_to="model"` 继续生成最终答复，不实现空闲父线程自动唤醒或子代理逐 token 桥接。用户从列表手动停止经 `POST /api/agui/background-tasks/{task_id}/cancel?thread_id=...` 将任务标记为 `cancelled_by=user`，通知明确告知主代理用户已手动停止、不要自动重试；API 另有 `GET /api/agui/background-tasks/{task_id}?thread_id=...` 返回完整 `result_text` 供前端 Markdown 弹窗展示，并保留 `GET /api/agui/async-subagents` 兼容别名。前端 `AsyncSubagentDock` 行内提供运行中任务的停止按钮，点击条目查看输出。

  前端 `frontend/components/chat/cards/AsyncSubagentDock.tsx` 复用 Orca 风格「运行中 / 已完成」胶囊与展开列表，支持 `task` 子代理和普通异步工具；任务行用「子智能体 / 后台工具」徽标区分类型，全为子智能体时胶囊带「子智能体 · 」前缀。异步子智能体不再渲染助手消息内的内联进度行；`ProcessSummary` 的「执行过程」面板同时展示异步 `task` 工具卡片（显示为「异步子智能体」，同步 `task` 显示为「子智能体」）；过程区按连续调用聚合为 `ToolRunCard`，`ToolCard` 通过 `utils/toolPresentation.ts` 的语义注册表识别领域工具、命令、搜索、MCP、子智能体和状态，`ToolResultView` 负责命令输出、Diff、图表、文件等结果展示，`ToolIcon` 提供统一图标。后台任务启动时中间件立即把 `status=started` 的 `ToolMessage` 回传父回调，父 AG-UI 流随即发出 `TOOL_CALL_RESULT`，胶囊无需等待快照即可出现。存在活跃后台任务时轮询 `GET /api/agui/background-tasks` 更新状态和结果摘要，不唤醒父 LLM。`AgentRunManager` 为 AG-UI 适配器设置 `subagent_visibility="hidden"`，后台执行剥离父回调避免子代理事件串入父流。

- `deepclaw/web_backend/common/errors.py`
  统一业务规则异常 `BusinessRuleError`，由 `create_app()` 注册的全局异常处理器转换为 `{"detail": ...}` 响应。

### Web 功能目录

- `deepclaw/web_backend/auth/`
  认证相关路由、请求模型、SQLModel、存储、服务与 FastAPI 依赖。账号始终以 `username` 登录；`display_name` 是可选资料，管理员在用户创建与编辑表单中配置，留空或清空后界面回退显示 `username`。`/api/auth/me`、登录和用户管理响应同时返回两者；更新资料时省略 `display_name` 或传 `null` 保持原值，传空字符串清空。

- `deepclaw/web_backend/auth/sso/`
  OIDC 单点登录。`models.py` 的 `sso_providers` 保存提供方，`auth/models.py` 的 `auth_identities` 保存 `(provider, external_id) -> user_id` 绑定；`store.py` 负责建表、空库时用 `SSO_PROVIDERS_SEED` 播种一次并提供管理端 CRUD。`oidc.py` 封装 authlib（`server_metadata_url` 自动发现、state/nonce/PKCE、id_token 验签），IdP 不返回 id_token 时回退 userinfo；`service.py` 负责 claim 与角色映射，`router.py` 提供公开的 `/api/auth/sso/providers`、`/{code}/start`、`/{code}/callback` 与管理端 `/api/auth/sso/config*`，后者由 `sso.manage` 控制。会话由 `SessionMiddleware`（`SSO_STATE_SECRET` 签名）承载，多 worker 天然一致；首次登录按 `SSO_AUTO_CREATE` 建号，随后复用 `AuthService.login_with_identity()` 签发既有不透明令牌。回调把令牌放在 URL fragment `#sso_token=...`，不进入服务端访问日志与 Referer。迁移为 `0007_auth_identities`、`0008_sso_providers`。

- `deepclaw/web_backend/system_logs/`
  系统日志采集与查询。`SystemLogStore` 定义存储契约，`service.py` 用有界队列异步批量写入；默认文件适配器按 `app` / `error` / `access` / `agent` 四类写 UTF-8 JSONL，单文件 100 MB、每类保留 10 个，`SYSTEM_LOG_RETENTION_DAYS` 默认 15 天。`capture.py` 的 `ApiLogMiddleware` 生成 `trace_id`、回写 `X-Trace-Id`，记录状态码、耗时与脱敏后的 JSON 摘要，SSE 只记录字节数与类型；日志 sink 在异常记录上附加脱敏 traceback。`/api/system/logs` 由 `logs.view` 控制，支持按时间、级别、来源、类别、业务模块、Trace ID 与关键词过滤，扫描超限时提示缩小范围。`console_log.py` 在 `main.run()` 中接管 stdout/stderr 写入 `${SYSTEM_LOG_DIR}/console.log`，按 `PROCESS_LOG_MAX_BYTES` / `PROCESS_LOG_BACKUPS` 轮转；`/api/system/process-logs` 用有界字节窗口与增量游标读取，读取时剥除 ANSI 控制码，前端只保留有限行数、禁止整文件加载。

- `deepclaw/web_backend/system_analytics/`
  系统管理使用概览。`chat_usage_records` 在 `SqlRunStore.create_run()` 创建 AG-UI Run 的同一事务内写入，`run_id` 主键保证重试不重复计数；统计表为空时 `initialize()` 会从 `agui_runs` 回填一次，覆盖未启用 Alembic 迁移的部署。浏览器页面可见时每 45 秒调用 `/api/system/usage/heartbeat` 续期，隐藏或关闭时主动下线，后端按 120 秒窗口统计 `user_presence_sessions` 中去重且启用中的账号。`GET /api/system/usage/overview` 返回在线人数与 Asia/Shanghai 时区的今日/本月/累计问答量；`GET /api/system/usage/accounts` 分页返回账号使用量、在线状态与最近使用时间，默认按累计降序。两个接口由 `system.usage.view` 控制，前端账号表使用独立能力 `canViewAccountUsage`（对应 `/api/system/usage/accounts`）。迁移为 `0004_chat_usage_records`、`0005_user_presence_sessions`、`0006_usage_user_created_index`。

- `deepclaw/web_backend/chat_feedback/`
  聊天回答反馈（点赞/点踩）。`chat_message_feedback` 按 `(user_id, thread_id, answer_index)` 唯一，记录评价结果与截断后的提问、回答摘要；`POST /api/chat/feedback` 写入、更新或取消当前用户对某条回答的评价，`GET /api/chat/feedback?thread_id=` 返回自己在该会话内的评价用于刷新后恢复按钮选中态，两者由 `chat.feedback` 控制；`GET /api/system/chat-feedback` 与 `POST /api/system/chat-feedback/delete` 供管理员分页查看和批量删除全量反馈，由 `system.feedback.view` 控制。迁移为 `0010_chat_message_feedback`。

- `deepclaw/web_backend/auth/rbac/`
  基于 Casbin 的 RBAC + ABAC 授权层。`rbac_model.conf` 定义「角色继承 + 资源归属」匹配规则，`rbac_policy.csv` 是基础策略（内置 user、admin，admin 继承 user）；`enforcer.py` 提供进程级单例、主体/资源属性对象与 `is_allowed()`，`dependencies.py` 提供 `require_permission(path, action, owner=...)` 依赖，`store.py` + `models.py` 把策略落到 `rbac_policy_rules` / `rbac_role_rules`（另有 `rbac_catalog_roles` 角色目录与 `rbac_policy_revision` 版本表），默认复用统一业务元数据数据库（`DATABASE_URL`，否则默认 `DEEPCLAW_HOME/deepclaw.db`）；`adapter.py` 的 `bootstrap_policy_store()` 负责建表、空库播种并补齐新增基础策略，`bootstrap.py` 在启动时调用它，`router.py` 提供 `/api/auth/rbac/*` 策略管理接口。角色目录与权限目录分两层：`store.py` 维护 `rbac_catalog_roles` 角色实体（内置 `user` / `admin` 只读，其余可增删改并统计在用账号数），`permissions.py` 定义可在界面勾选的功能权限及其真实 Casbin 路径动作映射，`router.py` 提供 `/api/auth/rbac/catalog/roles`（角色目录 CRUD 与 `PUT .../permissions` 原子替换）与 `/api/auth/rbac/catalog/permissions`（界面权限目录）。前端「角色管理」独立成页，`management/RbacManagementView.tsx` 负责左侧角色清单与右侧按模块分组的权限矩阵，`hooks/useRoleCatalog.ts` 同时加载角色目录与权限目录；用户管理页的角色下拉复用同一目录。权限目录只收录后端真实挂了 `require_permission` 的功能，避免界面可勾选而服务端不鉴权；`tests/test_rbac_permission_consistency.py` 双向校验「代码里的守卫都在目录里」与「目录里的规则都有真实守卫」。知识库、技能、渠道、设备路由使用 `require_permission(..., allow_guest=True)`：游客直接放行保持原有归属隔离，登录用户按角色策略判定。多进程部署下策略写入会递增 `rbac_policy_revision`，`lifespan.watch_rbac_revision()` 每 `REVISION_POLL_SECONDS`（默认 2 秒）比对版本号并重建授权引擎，避免只有收到写请求的进程生效。`RBAC_STORE_ENABLED=True` 时从数据库装载策略，失败回退策略文件；`RBAC_MODEL_PATH` / `RBAC_POLICY_PATH` 可外部覆盖模型与基础策略（需同时配置）。启动时在 `validate_runtime_settings()` 中加载，策略损坏直接启动失败。管理员专属接口、渠道 `scope=all` 与 RBAC 管理接口均走策略判定；资源归属仍由各模块的 owner 判断保留。注意 Casbin 的 `Enforcer(model)` 不会重建 g 规则链接，必须用 adapter 构造，否则角色继承静默失效。
- `deepclaw/web_backend/channels/`
  渠道共享模型、会话存储、消息处理服务、共享会话接口与总装配入口。
  `jobs.py` 定义独立的 `channel_jobs` 持久化任务表、`channel_leases` 数据库租约表及存储；消息按渠道、绑定、消息 ID 去重，同一会话在所有服务实例之间通过租约串行执行。`service.py` 编排执行与投递，`delivery.py` 隔离渠道发送故障，`recovery.py` 恢复原 Run 或补发已完成结果；流式进度按约 0.5 秒或终止事件保存，不逐 token 写库。`jobs_router.py` 提供任务查询及只补发/人工结束操作，接口响应不包含原始消息、正文或凭据。
  `lifespan.py` 是所有渠道共享生命周期入口，负责启动消息恢复器与连接监管；`runtime_manager.py` 统一提供绑定租约、失败退避和停止清理。飞书 SDK 的模块级事件循环通过 `feishu/connection.py` 的每绑定独立子进程隔离；父进程持久化消息后才确认 SDK 回调，取消运行时会回收连接进程和队列。

- `deepclaw/web_backend/channels/feishu/`
  飞书渠道适配与事件路由。

- `deepclaw/web_backend/channels/wecom/`
  企业微信智能机器人渠道：`client.py` 通过 WebSocket 长连接（`wss://openws.work.weixin.qq.com`）完成 `aibot_subscribe` 认证、心跳、`aibot_respond_msg` 流式回复与回执等待；`adapter.py` 沿用回调 `req_id` 与稳定 `stream_id` 将思考过程、工具调用和正文渲染为一条 Markdown 流式消息；`runtime.py` 每个绑定维护一条连接并接入 `runtime_manager.py`，`router.py` 提供 `/wecom/bindings` 创建与删除。

- `deepclaw/web_backend/channels/dingtalk/`
  钉钉渠道适配与事件路由。

- `deepclaw/web_backend/channels/weixin_clawbot/`
  微信 ClawBot 专属适配器、API 客户端、运行时、生命周期、状态辅助与管理路由。

- `deepclaw/web_backend/skills/`
  技能管理路由、请求模型与服务实现。

- `deepclaw/model_config.py` / `deepclaw/web_backend/model_router.py` / `deepclaw/web_backend/model_schemas.py`
  模型目录配置、管理员 API 与请求响应模型；用户管理相关的编辑/删除走 `/api/auth/users/update` 与 `/api/auth/users/delete`，禁止删除自己或最后一个管理员。配置默认从环境变量迁移为两个分类列表，管理员通过 `/api/models/catalog`、`/api/models` 及其子路径新增、编辑、删除、测试和切换大模型/语义模型；目录经 SQLModel 写入统一的 SQLite/PostgreSQL 元数据库，首次启动成功导入旧 JSON 后清理原文件，聊天只发送目录中该模型支持的推理等级，保存后清理智能体运行时缓存，目录仅展示脱敏密钥和请求头名称；具备模型写权限的用户可在 `ModelEditor.tsx` 主动查看密钥、配置多条请求头，并用当前表单试连。模型编辑器的“自动检测”会用最大 1 token 的轻量请求探测全部推理等级，仅把明确的“不支持该等级”剔除，网络、鉴权和配置错误必须单独报错；探测结果只回填表单，保存后才会写入目录。模型目录同时记录 `json_schema`、`json_object`、`none` 三种结构化输出能力，运行时上下文按本轮模型切换，推荐问题与 RAG 路由等内部结构化调用必须遵循该能力声明。大模型与语义模型运行时各自使用目录中的网关、密钥和请求头。

- `deepclaw/web_backend/knowledge_bases/`
知识库管理路由、请求模型、元数据存储与服务实现。上传接口先将原始文件保存到对象存储并登记独立的 `knowledge_upload_tasks` 任务，返回 202；每实例后台 worker 数由 `KNOWLEDGE_UPLOAD_WORKERS` 控制（默认 2，允许 1–8），原子领取任务，在线程中执行 PDF 解析和切片写入（只写 passage 索引，不做三元组抽取），按排队/解析/索引/成功/失败持久化阶段，前端轮询 `/api/rag/knowledge-bases/documents/upload-tasks`。进程异常中断的任务心跳过期后重新排队；部署多实例时共享元数据数据库和对象存储。知识库解析统一选择 `PDFParser`；PDF 直接解析，TXT/MD 等文本格式先生成 PDF，DOCX/PPTX/XLSX 等由 LibreOffice 转换为 PDF 后再解析。`create_document_parser()` 保留给非知识库上传场景。失败任务可由前端调用 `/api/rag/knowledge-bases/documents/upload-tasks/retry` 重新排队，或调用 `/upload-tasks/delete` 删除记录；两者都只允许操作 `failed` 状态的任务。
切片写入时附带 `state`（默认 `true`）与 `tenant_id`（多租户预留，当前统一为空）两个元数据字段；`POST /api/rag/knowledge-bases/documents/chunks/update` 支持修改单个切片的正文（会重新生成向量）或切换 `state`。RAG 检索用 `filter_conditions={"metadata.state": {"$ne": False}}` 排除停用切片：PG 走 `metadata ->> 'state' IS DISTINCT FROM 'false'`，ES 走 `must_not term`，因此缺少 `state` 的历史切片仍视为开启，无需先回填。

### 客户端设备执行

- `deepclaw/web_backend/devices/installer.py`：公开安装包发布状态 `/api/devices/installer` 与 Windows x64 附件下载 `/api/devices/installer/windows-x64`，只分发 `.deepclaw/downloads/DeepClaw-Setup-x64.exe`。`desktop/scripts/publish-installer.mjs` 在 `pnpm package:win` 完成后自动发布；Docker 需只读挂载下载目录，详见 `docs/local-devices.md`。网页下载组件位于 `management/devices/DeviceDownload.tsx`，状态查询由 `hooks/useDeviceInstaller.ts` 承载。

- `deepclaw/web_backend/devices/`：设备配对、用户归属管理、WSS 连接和共享数据库任务队列。`store.py` 使用 SQLModel 原生异步会话，只延迟创建 `devices`、`device_pairings`、`device_tasks`；默认复用统一业务元数据数据库（`DATABASE_URL`，否则 `DEEPCLAW_HOME/deepclaw.db`）。应用关闭释放已创建连接池。
- `deepclaw/middleware/device_tools.py`：每次模型调用按可信用户身份、在线授权和本轮 `device_id` 动态注入当前设备实际启用的带 `device_` 前缀工具，最多 7 个：`device_read`、`device_write`、`device_edit`、`device_shell`、`device_grep`、`device_find`、`device_ls`。`device_edit` 使用唯一且不重叠的 `old_text/new_text`；`device_shell` 是 Bash/PowerShell 合并入口，`shell=auto` 按平台选择。执行再次校验，禁止回退服务端操作客户端路径。网页 `device_id=null` 禁用本轮设备工具。
- `TODO-20261225-01`：设备图片读取代码已完成，待真实图片模型在线验收；未获明确授权前不要扩展图片压缩或多模型兼容。
- `desktop/`：Tauri v2 + Rust + React + TypeScript 本机助手。`src-tauri/src/runner.rs` 承载连接、SQLite 去重、权限和任务串行，`src-tauri/src/executor.rs` 执行 `read/write/edit/shell/grep/find/ls`，`src/renderer` 为控制台。默认启用全量 7 个工具，客户端提供轻量 4 个（`read/write/edit/shell`）与全量 7 个快捷预设；旧版三个能力组只做兼容。总开关由本机控制，重启、断线后关闭。操作审批只有「请求批准」（默认，写入、编辑和命令逐次确认）和「完全访问权限」（已开启能力自动执行）两档。启动时把 WebView2 数据目录固定到 `%LOCALAPPDATA%\com.deepclaw.assistant\webview2`，已有 `WEBVIEW2_USER_DATA_FOLDER` 时尊重覆盖，避免更新后旧缓存锁影响启动。Shell 只允许 `auto/bash/powershell` 固定适配模式，不接受任意可执行路径；命令拥有当前账户权限，授权工作目录不是进程沙箱。
- 前端 `chat/management/DeviceManagementView.tsx` 编排设备管理，子组件位于 `management/devices/`；`hooks/useDevices.ts` 管理当前账号设备与选择，`shared/DevicePicker.tsx` 供聊天选择设备。网页仅展示权限和撤销凭据，不提供远程开启接口。
- `management/devices/DeviceConnectionPanel.tsx` 在设备列表上方常驻展示当前网页 origin 作为服务器地址，生成配对码后在同一区域展示；`DeviceCopyField.tsx` 复用地址和配对码的复制、反馈及手动选择能力。地址只在浏览器挂载后获取，不包含路径、查询参数和哈希。
- `desktop/src-tauri/src/updates.rs`：基于 Tauri 更新清单每分钟检查已配对服务器。更新必须是两段式：用户先点击下载并完成 SHA-512 校验，状态进入 `ready`；再次点击安装后才停止任务，由更新辅助脚本等待应用退出，以 `/S /UPDATE` 静默安装并在安装完成后自动重启。禁止自动下载、退出自动安装和降级。`UpdatePanel.tsx` 独立展示下载进度与安装确认。`devices/installer.py` 公开安装包状态与固定命名附件；发布器先分发版本文件，最后原子替换清单，禁止不同内容覆盖同一版本。需整体挂载 `.deepclaw/downloads`，不新增数据库迁移。
- `/api/devices` 提供设备列表；`POST /pairings` 创建登录用户配对码；`POST /pairings/claim` 是公开入口，由一次性高熵配对码自身鉴权并原子消费，禁止追加登录用户令牌要求；`DELETE /{device_id}` 撤销，`GET /{device_id}/tasks` 查询，`POST /{device_id}/tasks/{task_id}/cancel` 请求取消；`/connect` 是设备专用令牌鉴权的 WebSocket。
- 稳定任务 ID 和客户端执行前持久化阻止重复执行；事件序号去重，终止状态不回退；未知任务的取消也必须持久化。不得对 `uncertain` 自动重新执行。
- 设备部署、权限边界和回退见 `docs/local-devices.md`。桌面验证：`cd desktop` 后执行 `pnpm build`、`pnpm test`；后端、网页测试仍遵守本文件原有并行约定。

### 核心能力层

- `deepclaw/agents/general/`
  通用 Agent 组装、上下文、状态与运行时相关逻辑；`general/agent.py` 的 `GeneralAgent.build_agent` 直接承载构建实现。
  通用 Agent 不带业务默认系统提示词：默认提示词由接入方在自身 Agent 或中间件里给出，本仓库不内置知识网络、数据查询口径等业务文案。
  摘要压缩使用 `SummarizationMiddleware(trigger=("fraction", 0.8))`：优先读取上一条 `AIMessage.usage_metadata.total_tokens`，缺失时回退本地 `count_message_tokens`；阈值基于 `MODEL_CONTEXT_WINDOW`。
  `general/utils.py` 承载 Store 用户命名空间与技能同步：`user_namespace()` / `user_namespace_factory()` 按运行时身份（`runtime.server_info.user.identity`，取不到时回退 `default`）计算 `filesystem` 命名空间，`sync_skills_store()` 用 `StoreBackend` + `await aupload_files()` 把本地技能目录写进指定用户的命名空间，并用"比较一级技能目录集合"判断是否需要同步（未变化时只做一次查询、不写入）；全局配置 `backend_type=store` 时 `agent.py` 只声明 `skills=[SKILLS_VIRTUAL_ROOT]`，技能实际读写都落在该用户命名空间里；`GeneralAgent.build_agent` 接收运行期 `backend_type`，不再直接依赖进程环境值。

- `deepclaw/agents/rag/`
  RAG Agent 组装、上下文与状态定义；`rag/agent.py` 的 `RagAgent.build_agent` 直接承载构建实现。

- `deepclaw/common/`
  Elasticsearch、向量数据库抽象、混合检索（BM25 + 向量 + RRF）、PDF 切分等通用算法实现。

- `deepclaw/common/object_storage/`
  对象存储抽象与实现。`ObjectStorage` 是 ABC 端口，统一提供写入、读取、删除和前缀列举能力；`LocalObjectStorage` 用 `root/bucket_name/file_path` 模拟对象存储，`MinioObjectStorage` 与 `RustfsObjectStorage` 使用 S3 兼容协议；`ObjectStoragePDFReader` 把对象存储适配给 PDF/Docling 解析器。知识库上传和图表资源都默认走本地实现，配置 `OBJECT_STORAGE_PROVIDER=minio` 或 `OBJECT_STORAGE_PROVIDER=rustfs` 后统一切换远端。标准 Compose 部署使用 `deploy/deploy.sh`、`deploy/docker-compose.app.yml` 与 `deploy/docker-compose.middleware.yml`，Docker 网络统一为 `deepclaw`。

- `deepclaw/common/docling_parser.py`
  Docling 统一文档解析适配器。按文件后缀选择 Docling 或回退解析器，将 PDF、DOCX、PPTX、XLSX、HTML、Markdown、TXT 转换为现有知识库兼容的 LangChain Document 切片，并保留标题路径、页码和 Docling 元数据。

- `deepclaw/common/vector_store/`
  向量数据库抽象层，包含通用 `AbstractVectorStore`、统一创建入口 `create_vector_store()`、默认的 SQLite + sqlite-vec 实现（`sqlite_vec.py`，单文件、零中间件，关键词检索用子串加 Python 打分以适配中文）、Elasticsearch 实现，以及基于 PostgreSQL + pgvector + pg_search 的实现。限定文档 ID 的 `vector_search_by_ids()`、按元数据列出全部 ID 的 `list_ids_by_filter()` 与索引清理 `clear_index()` 统一由此层提供；ES 批量写入保留外部传入的 ID，PG 元数据数组列表过滤表示任一匹配，ES 建索引使用 `ik_smart` 中文分词（缺失插件时回退默认分词）并在写入前自动建索引。混合检索由 `retrieve_with_rrf()` 提供：分别取 BM25 关键词检索与向量检索结果，再按 RRF 融合（每路保底 `k // 3` 个名额，避免单路独有命中被另一路的共识噪声挤出），是当前 RAG 检索的唯一实现；返回项的 `score` 是融合分，单路原始分放在 `raw_score`。

- `deepclaw/common/__init__.py`
  导出公共类型。知识库上传以新生成的 `document_id` 作为来源整体替换 passage 索引，删除文档按相同来源清理；同名文件再次上传仍创建新文档，不自动覆盖旧文件。

### 已移除：Graph RAG

图 RAG（`deepclaw/common/graph_rag/`、`BaseGraphRAG`/`ElasticGraphRAG`/`PgGraphRAG`、`create_graph_rag()`）已整体移除，原因是查询时的实体抽取与图谱扩展太慢、检索收益一般。当前形态：

- 知识库只维护 passage 索引（`kb_<knowledge_base_id>_passages`），上传只写切片、不再做三元组抽取，删除按 `document_id` 清理来源
- 检索统一走 `AbstractVectorStore.retrieve_with_rrf()`（BM25 + 向量 + RRF），检索入参是 state 里的 `index_names`（知识库 `passage_index` 列表，支持一次检索多个知识库），召回条数由 `RAG_TOP_K`（默认 15）控制、单路候选量为 `max(RAG_TOP_K * 4, 20)`；`graph_name` 已从 state、agent 白名单和前端请求中移除
- `knowledge_bases.index_prefix` / `entity_index` / `relation_index` 三个字段已从模型、API 与前端类型中删除；`SQLModelKnowledgeBaseMetadataStore._ensure_init()` 会在启动时 best-effort 清理存量库中的这三列（PostgreSQL 走 `DROP COLUMN IF EXISTS`，SQLite 按语句失败跳过），旧数据行仍可正常读取
- `deepclaw/web_backend/agent/run_store.py` 的旧数据归类依据 `index_names`（兼容历史数据的 `index_name`）：把早期被错存为通用 agent 的 RAG run 修正为 `rag`，以及从 checkpoint 回填 Thread 索引时判断 agent

- `deepclaw/middleware/`
  业务开关、RAG 注入、MCP、工具搜索，以及 `cron` 工具实现等中间件与运行时扩展。
  MCP 工具由 `mcp.py` 的 `MCPMiddleware` 用同名工具副本交给 ToolNode 执行（`request.override(tool=...)`），不要把调用改回在中间件里直接 `tool.ainvoke`：那样 LangGraph 不发出 `on_tool_start` / `on_tool_end`，AG-UI 也就没有 `TOOL_CALL_RESULT`，前端只能等运行结束才看到工具输出。工具副本按 coroutine 签名选择 `config` / `runnable_config` 传参，传错会把 RunnableConfig 混进 MCP 工具参数。`mcp2tool` 已改由 FastMCP Client 负责传输、会话和结果读取，但 `_meta` 透传、进度回调、工具结果格式和 LangGraph ToolNode 事件仍由本层保持；`tests/test_middleware_mcp.py` 和 `tests/test_mcp2tool_fastmcp.py` 覆盖这些行为。`MCP_SKILLS_ENABLED=True` 时，`MCPMiddleware` 通过 `mcp2tool/skills.py` 发现技能，只在系统提示词注入名称和描述，完整内容必须由模型调用 `load_mcp_skill` 后经 FastMCP `read_skill()` 校验加载；不允许猜测 URI 或跨服务加载未发现技能。
  工具搜索由 `tool_search.py` 的 `DeferredToolMiddleware` 提供（`USE_TOOL_SEARCH=True` 启用，装配时插在 `DeviceToolsMiddleware` 之前）：工具先只暴露名称（系统提示词 `<available-deferred-tools>`），模型调用 `tool_search` 取回 JSON 架构后，名称记入 state 的 `surfaced_tools`，后续每轮模型调用都会把这些工具重新绑定进 `request.tools` 形成闭环；`deferred_tool` 目录按当前工具集名称比对、变化即重建，避免与 MCP 每轮刷新的工具集脱节。设备工具位于内层中间件注入，始终直接绑定、不进延迟目录。`tests/test_tool_search.py` 覆盖匹配、闭环与缓存重建。
  斜杠技能选择链路仅在通用 Agent 的 `deep` 运行模式启用：`frontend/components/chat/utils/slashMenu.ts` 的 `filterSlashMenuItems` / `replaceSlashQuery` / `extractSelectedSkillNames` / `splitLeadingSkillTokens` 与 `shared/SlashCommandMenu.tsx` 在深度模式统一展示命令和已启用技能，轻量模式只展示 `/new`、`/compact` 且不识别技能标签；输入框开头已选技能由 `shared/ComposerSkillChip.tsx` 渲染为标签，`inputValue` 仍保留 `/skill-name` 前缀以支持退格删除和重试；助手正文中匹配已启用技能或 `/new`、`/compact` 的命令（含行内代码）在深度模式由 `cards/AssistantMessageBody.tsx` 的 Markdown 渲染器显示为 `inlineSlashCommand` 标签；`useChatRuntime.ts` 仅在深度模式从最终消息提取规范技能名写入 `state.selected_skills`（最多 8 个，去重保序），前端不拼接 `SKILL.md`。后端路由按实际 `runtime_mode` 过滤允许的 state 字段，非 `deep` 模式丢弃 `selected_skills`；`common/agui_runs.py` 的异步 `_with_trusted_state` 在创建和恢复 Run 时按当前用户可见启用技能校验并始终覆盖该字段；`skill_selection.py` 的 `SkillSelectionMiddleware` 只装配在通用 Agent 的 `deep` 分支，RAG Agent 与通用 `standard` 模式不装配，物化当前用户技能后在模型请求中临时追加 `<skill>` 正文，不写入会话消息 state；模型继续调用工具时保留选择以持续注入，最终回答完成后以 `Overwrite([])` 清空选择。
  聊天文件由 `deepclaw/middleware/files/` 提供，通用与 RAG Agent 共用。`middleware.py` 定义 `FileMiddleware` 及其注册的文件工具，包入口导出 `FileMiddleware`。上传、读取、搜索和下载使用可信账号及角色权限，DOC 通过随镜像安装的 LibreOffice 转换为 PDF 后解析，元数据存入统一数据库，原件和带版本的解析缓存使用对象存储。生成 Markdown / Word / PDF 时，正文里的图表地址（`/api/charts/<文件名>`）与聊天文件下载地址（`/api/files/<文件 ID>/download`）由 `files/images.py` 自动内联：Markdown 写 base64 data URI，Word 用 `generate_docx(markdown, images)` 嵌入图片，PDF 先生成带图 DOCX 再由 LibreOffice 转换；外部地址和超过 8 MB 的图片保持原样。生成 Markdown / Word / PDF 时，正文里的图表地址（`/charts/<文件名>`）与聊天文件下载地址（`/api/files/<文件 ID>/download`）由 `files/images.py` 自动内联：Markdown 写 base64 data URI，Word 用 `generate_docx(markdown, images)` 嵌入图片，PDF 先生成带图 DOCX 再由 LibreOffice 转换；外部地址和超过 8 MB 的图片保持原样。聊天文件工具统一使用 `list_chat_files`、`read_chat_file`、`grep_chat_file`、`write_chat_file`，避免与 DeepAgent 自带工作区文件工具重名；客户端设备工具统一加 `device_` 前缀。`read_chat_file` 首次读取 PDF 或 DOC 时会渲染最多两页无法提取文字的页面，也可指定页码。图片只加入当次模型输入。前端 `#/knowledge/files` 汇集手动上传、聊天附件和模型产物，支持预览、收藏和按账号设置未收藏文件的保留天数。接口和工具契约见 `docs/file-middleware.md`。
  定时任务由 `cron/cron_tool.py` 和 `web_backend/schedules.py` 共用 `cron/schedule_store.py`，按当前登录账号隔离。任务表 `scheduled_tasks` 与结果表 `scheduled_task_runs` 使用统一业务元数据数据库。应用生命周期启动轮询 worker，原子领取到期任务，停机期间遗漏的周期只补执行一次，过期的运行标为失败。旧 `cron_jobs` 记录缺少账号归属，继续保留为历史数据。
  用户可设置一次性时间、以整数秒为单位的固定间隔或带 IANA 时区的 Cron。Cron 支持传统的五段「分 时 日 月 周」和增加开头秒字段的六段表达式。固定间隔按原计划推进，后台每秒检查到期任务。任务可交付固定内容，或通过 `cron/agent_runner.py` 进入应用预热的完整智能体图生成正文，完整继承系统提示词、工具、MCP、技能和账号权限。Markdown、Word 产物复用统一对象存储，位于 `scheduled-task-results/<账号>/<任务>/<执行批次>.<扩展名>`，经鉴权下载。前端 `#/schedules` 管理任务，右上角铃铛显示执行结果、完成时间、未读数量与下载入口。
  NL2SQL 相关逻辑在 `deepclaw/middleware/nl2sql/`，DDL 拉取采用可注册 fetcher 架构（`ddl/base.py` + 各数据库实现如 `ddl/pgsql.py`）。
  图表生成在 `deepclaw/middleware/chart/`，其中 `charts/` 是基于 matplotlib 的 9 种图表渲染引擎（bar/line/pie/column/scatter/area/histogram/funnel/radar）源码包，`ChartMiddleware` 负责 Agent 工具适配；核心渲染层无 langchain 依赖，可独立发布为 MCP Server。`storage.py` 把生成的 PNG 写入统一对象存储的 `chart-assets` 桶，对象键为 `charts/<timestamp>_<uuid>.png`，并按 `CHART_RETENTION_HOURS` / `CHART_MAX_FILES` 清理；`GET /charts/{file_name}` 从对象存储读取并兼容本地历史工作区文件。
  消息时间不落任何镜像表：`deepclaw/web_backend/common/agui_runs.py` 的 `_collect_message_created_at()` 直接遍历 LangGraph checkpoint 历史（每个 super-step 的 `checkpoint["ts"]`，即 `StateSnapshot.created_at`）推导出 `message_id -> UTC ISO8601` 映射；它只依赖图对象与运行配置，不依赖 Agent 抽象。

- `deepclaw/tools/`
  天气、网页抓取、检索等工具导出；`cron` 相关实现已归档到 `deepclaw/middleware/cron/`。
  `deepclaw/tools/ask_user.py`：基于 LangGraph `interrupt` 的人机协作提问工具；向客户端发送结构化问题载荷，并通过 `Command(resume=...)` 接收用户回答。
  `deepclaw/tools/retriever.py`：提供惰性单例 `get_default_retriever()`，以及基于 `ToolRuntime` 读取 `state.index_names` 的 `retrieve_context` 工具（走 `retrieve_with_rrf()` + `RAG_TOP_K` + 排除停用切片）。它是通用 Agent 按需检索知识库的唯一入口：`GeneralAgent.allowed_state_keys` 已放开 `index_names`，并把该工具加入 `get_common_tools()`；知识库问答模式仍由 `RAGMiddleware` 自动注入检索结果。

- `deepclaw/sandbox/`
  OpenSandbox 与 CubeSandbox 执行后端实现；CubeSandbox 通过 E2B 兼容 API 接入。
  `local_shell.py` 继承 DeepAgents `LocalShellBackend`，Windows 子进程输出以 `utf-8 + surrogateescape` 读入，出现非法 UTF-8 时回退到 OEM/ANSI 代码页解码，避免 UTF-8 模式下中文乱码。 同时在 Windows 下生成 `.skill_runtime/bin/python.cmd` 与 `python3.cmd` 并前置到子进程 PATH，两者统一指向后端当前的 Python 环境，避免命中 Microsoft Store 占位程序。

- `deepclaw/patch/`
  第三方库补丁与适配。
  `deepclaw/patch/ag_ui_langgraph.py` 为 `ag_ui_langgraph` 的流式事件补丁：Python 适配层
  在 `on_chat_model_stream` 分片同时携带推理与正文时只发推理事件并提前返回，会静默丢掉正文
  （官方 issue #2008 / PR #2009，Python 侧尚未跟进）。补丁在图的 `astream_events` 上把这类
  分片拆成「纯推理」与「纯正文」两个事件，由 `AgentRunManager` 初始化时安装。
  同时保留异步子代理 `HumanMessage` 的 `lc_source/lc_data` 通知 metadata，映射到 AG-UI 消息 metadata，供前端任务卡片识别。

- `deepclaw/settings.py`
  主服务环境变量入口。

- `deepclaw/utils/`
  仓库级工具函数包。当前按主题拆分为：
  - `model_factory.py` — `get_chat_model()` / `get_embedding_model()`
  - `time_utils.py` — `get_current_time()`
  - `token_count.py` — 基于 `tiktoken` 与 `huggingface/tokenizers` 的 token 计数
  - `db.py` — 异步数据库 URL 转换、异步引擎与会话工厂创建，供 web 层与中间件共用
  - `__init__.py` — 统一兼容导出入口，外部继续使用 `from deepclaw.utils import ...`

- `deepclaw/constant.py`
  定义：
  - `PACKAGE_DIR` / `ROOT_DIR`
  - `is_source_checkout()` / `resolve_home_path()`
  - `HOME_PATH`（源码检出为仓库 `.deepclaw`，pip 安装为 `~/.deepclaw`，`DEEPCLAW_HOME` 可覆盖）
  - `WORKSPACE_PATH = HOME_PATH/workspace`
  模块级常量统一使用全大写命名；新增常量必须沿用该约定。运行期数据目录禁止写进 `site-packages`，新增路径一律走这里的解析函数。

### 部署目录

- `deploy/deploy.sh`
  唯一部署入口（`bash deploy/deploy.sh ENV ACTION`），`repo_dir` 取脚本上一级，因此也支持在 `deploy/` 目录内直接 `bash deploy.sh`。命令覆盖构建、发布、按环境打包、离线包导入、单服务重启与运维；失败时输出停留阶段与退出码，应用启动失败会额外打印容器状态、健康检查详情和最近 200 行日志。
- 持久化目录统一由环境配置的 `DATA_BASE_DIR` 派生：`data/backend`、`logs/backend`、`data/postgres`、`config/postgresql/initdb`、`data/rustfs`、`certs`、`logs/gateway`。Compose 用具名卷绑定这些目录，卷名带宿主机路径摘要后缀，路径变化不会复用旧卷；脚本负责创建目录、按容器内 UID/GID 修正属主，检测到旧数据挂载而新目录为空时询问迁移、使用空目录或取消，也可用 `--migrate-data` / `--fresh-data` 免交互指定。
- 应用只有后端一个镜像，`frontend/out` 在构建期打进镜像；因此 `deploy/docker-compose.app.yml` 只有 `backend` 与 `migrate` 两个服务，发布、打包和镜像清理都按单镜像处理。
- `deploy/environments/{local,dev,test,pro}` 各含 `config.env`（Compose 与宿主机挂载参数）、`backend.env`（应用变量）和可选 `docker-compose.override.yml`（项目名、托管迁移开关）。local 使用独立网络 `deepclaw-local`，其余环境共用 `deepclaw` 网络。
- `deploy/openresty/deepclaw.conf` 只写 HTTP 入口和公共代理规则，HTTPS 监听由 `deploy/deploy.sh` 按 `GATEWAY_HTTPS_ENABLED` 生成到 `deploy/openresty/https.listen.conf`；网关 access 日志写入 `logs/gateway/access.jsonl`，容器内按天轮转并保留 14 天。

### 启动入口

- `deepclaw/main.py`
  当前对外统一从这里启动。修改启动装配逻辑时，优先改 `web_backend/app.py` 与 `web_backend/lifespan.py`。
  既支持 `python -m deepclaw.main`，也通过 `[project.scripts]` 暴露为 `deepclaw` 命令。

## 启动与运行

### 后端

```bash
cp .env.example .env
uv sync --dev
uv run python -m deepclaw.main
```

### 前端

```bash
cd frontend
pnpm install
pnpm dev
pnpm build
```

注意：

- 开发态前端地址是 `http://localhost:3000`
- 前后端分离部署，后端只提供 API，不再挂载 `frontend/out` 静态页面

### 打包与 pip 安装

`pyproject.toml` 已配置标准打包（`[build-system]` 用 setuptools），源码检出与安装态共用同一份代码：

- `pip install .` 装 wheel，`pip install -e .` 可编辑安装；两者都暴露 `deepclaw` 命令（`[project.scripts]` → `deepclaw.main:run`）
- `[tool.setuptools.packages.find]` 只包含 `deepclaw*` 与 `mcp2tool*`；`mcp2tool` 是 `deepclaw.middleware.mcp` 的运行时依赖，漏掉会导致启动直接 ImportError。MCP 运行时使用 `fastmcp>=4.2,<5`（会引入 `mcp>=2.3,<3`），不要重新加入 `langchain-mcp-adapters`。
- `[tool.setuptools.package-data]` 把 RBAC 的 `rbac_model.conf` / `rbac_policy.csv` 带进 wheel；新增运行期数据文件必须同步登记
- 新增运行期依赖时同步 `pyproject.toml`；`sqlite-vec` 是默认向量后端的一部分，缺失会让 `VECTOR_STORE_BACKEND=sqlite` 启动即报错
- `enforcer.resolve_rbac_paths()` 默认按 `rbac_model.conf` / `rbac_policy.csv` 找包内文件，并允许 `<repo>/data/` 同名文件覆盖；重命名这两份文件时必须同步改常量，否则安装态启动会报“RBAC 模型/策略文件不存在”
- SQLAlchemy 异步扩展依赖 `greenlet`，必须在 `dependencies` 显式声明，不能依赖传递解析
- SQLModel ≥ 0.0.50 把 `datetime` 列映射成带时区的 `UTCDateTime`，写入无时区值会直接报 `Datetime values must have timezone information`。本项目统一按无时区 UTC 存储，所有时间列必须显式写成 `Field(..., sa_type=DateTime)`；漏写会让干净环境（新装 sqlmodel）启动时失败，`tests/test_model_datetime_columns.py` 负责兜底

打包自检（不需要联网安装全部依赖）：

```bash
uv build --wheel --out-dir .tmpbuild
# 或在干净环境里验证
uv venv .tmpvenv && uv pip install --python .tmpvenv/Scripts/python.exe .
```

## 环境变量边界

### 主服务配置

`deepclaw/settings.py` 当前识别：

- `HOST`
- `PORT`
- `LOCAL_HOST`
- `OPENAI_API_BASE`
- `OPENAI_API_KEY`
- `CHAT_MODEL_NAME`
- `MODEL_CONTEXT_WINDOW`
- `EMBEDDING_MODEL_NAME`
- `ES_URL`
- `ES_URSR`
- `ES_PWD`
- `OBJECT_STORAGE_PROVIDER`
- `LOCAL_STORAGE_ROOT`
- `MINIO_ENDPOINT_URL`
- `MINIO_ACCESS_KEY`
- `MINIO_SECRET_KEY`
- `MINIO_SERVICE_ADDRESSES`
- `RUSTFS_ENDPOINT_URL`
- `RUSTFS_ACCESS_KEY`
- `RUSTFS_SECRET_KEY`
- `RUSTFS_SERVICE_ADDRESSES`
- `KNOWLEDGE_UPLOAD_WORKERS`
- `RAG_TOP_K`
- `TAVILY_API_KEY`
- `BACKEND_TYPE`（首次初始化默认，之后由「智能体管理」维护）
- `AGENT_RUNTIME_MODE`（首次初始化时新对话默认模式，`standard` / `deep`）
- `BACKGROUND_TASKS_ENABLED`（深度模式是否启用 DeepClaw 原生后台任务运行时，默认 true）
- `BACKGROUND_TASK_TIMEOUT_SECONDS`（单个后台任务超时秒数，默认 1800）
- `BACKGROUND_TASK_MAX_CONCURRENT`（单进程并发后台任务上限，默认 8）
- `BACKGROUND_TASK_HEARTBEAT_SECONDS`（后台任务租约心跳刷新间隔，默认 10 秒）
- `BACKGROUND_TASK_RECOVERY_STALE_SECONDS`（启动恢复只清理心跳早于该秒数的遗留任务，默认 30 秒）
- `BACKGROUND_TASK_RESULT_MAX_CHARS`（后台结果写入存储并注入模型上下文的最大字符数，默认 20000）
- `DATABASE_URL`（统一 SQLAlchemy 数据库连接，支持 PostgreSQL 与 SQLite；未配置时默认 `DEEPCLAW_HOME/deepclaw.db`）
- `DATABASE_SCHEMA`（可选，当前仅 PostgreSQL 支持；应用 schema，使用小写字母、数字和下划线，以字母或下划线开头）
- `DATABASE_MANAGED_MIGRATIONS`（当前仅 PostgreSQL 支持的生产迁移开关；生产发布为 true，开发默认 false 并在启动时自动建表）
- `VECTOR_STORE_BACKEND`（`sqlite` 默认 / `pgsql` / `elasticsearch` / `none`；`sqlite` 走 SQLite + sqlite-vec 单文件，无需中间件）
- `SQLITE_VECTOR_DB_PATH`（sqlite 后端的数据库文件路径，默认 `HOME_PATH/vector.db`）
- `LANGSMITH_API_KEY`
- `USE_COPILOTKIT`
- `USE_TOOL_SEARCH`
- `MCP_CONFIG`
- `MCP_SKILLS_ENABLED`
- `AGUI_RUN_RETENTION_SECONDS`
- `AGUI_THREAD_RETENTION_SECONDS`
- `AGUI_RUN_MAX_EVENTS`
- `AGUI_RUN_CLEANUP_INTERVAL_SECONDS`
- `AGUI_RUN_POLL_INTERVAL_SECONDS`
- `AGUI_RUN_RECURSION_LIMIT`（默认 10,007，与 LangGraph 官方默认值一致，限制单次运行的步数）
- `OPEN_SANDBOX_CODE_INTERPRETER_IMAGE`（OpenSandbox 代码解释器镜像）
- `CUBE_SANDBOX_API_URL` / `CUBE_SANDBOX_API_KEY` / `CUBE_SANDBOX_TEMPLATE`（CubeSandbox 连接与模板）
- `CUBE_SANDBOX_TIMEOUT_SECONDS` / `CUBE_SANDBOX_COMMAND_TIMEOUT_SECONDS` / `CUBE_SANDBOX_USE_VOLUMES`
- `CHART_PUBLIC_URL`
- `CHART_RETENTION_HOURS`
- `CHART_MAX_FILES`
- `RBAC_MODEL_PATH`
- `RBAC_POLICY_PATH`
- `RBAC_STORE_ENABLED`
- `AUTH_ADMIN_USERNAME`（默认 `deepclaw`）
- `AUTH_ADMIN_PASSWORD`（代码默认空；部署配置应设置强口令）
- `CORS_ALLOW_ORIGINS`（逗号分隔；默认 `*`，通配模式不启用浏览器凭据）
- `AUTH_TOKEN_EXPIRE_DAYS`
- `AUTH_ALLOW_REGISTRATION`（是否开放公开注册，默认 `false`，账号由管理员创建）
- `AUTH_LOGIN_MAX_ATTEMPTS`（连续登录失败锁定阈值，默认 5）
- `AUTH_LOGIN_LOCK_MINUTES`（登录失败锁定分钟数，默认 15）
- `SSO_ENABLED`（是否启用 OIDC 单点登录，默认 `false`）
- `SSO_STATE_SECRET`（state 与会话 Cookie 签名密钥；启用 SSO 时必填且至少 32 字符，多实例必须一致）
- `SSO_STATE_TTL_SECONDS`（登录 state 有效期，默认 600）
- `SSO_AUTO_CREATE`（首次 SSO 登录是否自动建号，默认 `true`）
- `SSO_DEFAULT_ROLE`（角色映射未命中时的默认角色，默认 `user`）
- `SSO_REDIRECT_BASE`（对外访问根地址，用于回调与登录跳转；留空使用当前请求地址）
- `SSO_HTTP_TIMEOUT_SECONDS`（OIDC 发现与令牌请求超时，默认 10）
- `SSO_PROVIDERS_SEED`（仅空库时导入一次的提供方 JSON，之后以数据库为准）
- `SYSTEM_LOG_BACKEND`（日志存储适配器，当前仅 `file`）
- `SYSTEM_LOG_DIR`（结构化日志与 `console.log` 目录，默认 `HOME_PATH/logs/backend`）
- `SYSTEM_LOG_RETENTION_DAYS`（结构化日志保留天数，默认 15）
- `PROCESS_LOG_MAX_BYTES` / `PROCESS_LOG_BACKUPS`（控制台日志单文件大小与轮转数量，默认 100 MB / 5）
- `/api/models/catalog`、`POST /api/models`、`PUT/DELETE /api/models/{model_id}`、`POST /api/models/{model_id}/test`、`POST /api/models/test-draft`、`POST /api/models/detect-reasoning-efforts`、`POST /api/models/detect-context-window`、`POST /api/models/{model_id}/activate`：管理员维护、测试、自动检测推理等级与上下文窗口和切换大模型与语义模型目录；模型配置页位于前端 `ModelManagementView.tsx`。

### 渠道配置

`deepclaw/web_backend/channels/config.py` 当前识别：

- `CHANNEL_AGENT_API_URL`
- `CHANNEL_AGENT_CONNECT_TIMEOUT_SECONDS`（默认 10）
- `CHANNEL_AGENT_READ_TIMEOUT_SECONDS`（默认 90）
- `CHANNEL_AGENT_STREAM_RETRIES`（默认 3）

`deepclaw/web_backend/channels/weixin_clawbot/settings.py` 当前识别：

- `WEIXIN_CLAWBOT_API_BASE_URL`
- `WEIXIN_CLAWBOT_PRINT_QRCODE_ON_STARTUP`
- `WEIXIN_CLAWBOT_AUTO_POLL_ON_STARTUP`
- `WEIXIN_CLAWBOT_LOGIN_POLL_INTERVAL_SECONDS`
- `WEIXIN_CLAWBOT_MESSAGE_POLL_INTERVAL_SECONDS`
- `WEIXIN_CLAWBOT_DEFAULT_REPLY_MODE`
- `WEIXIN_CLAWBOT_REQUEST_TIMEOUT_SECONDS`

`deepclaw/web_backend/channels/feishu/settings.py` 当前识别：

- `FEISHU_DEFAULT_DOMAIN`（默认 `feishu`，可选 `lark`）
- `FEISHU_DEFAULT_GROUP_POLICY`（默认 `mention`，可选 `open`）
- `FEISHU_DEFAULT_STREAMING`（默认 `false`）
- `FEISHU_RUNTIME_RECONNECT_SECONDS`（默认 5）

`deepclaw/web_backend/channels/wecom/settings.py` 当前识别：

- `WECOM_WS_URL`（默认 `wss://openws.work.weixin.qq.com`）
- `WECOM_DEFAULT_STREAMING`（默认 `True`）
- `WECOM_HEARTBEAT_INTERVAL_SECONDS`（默认 30）
- `WECOM_REPLY_ACK_TIMEOUT_SECONDS`（默认 5）
- `WECOM_CONNECT_TIMEOUT_SECONDS`（默认 15）

### 可观测性

- `PHOENIX_COLLECTOR_ENDPOINT`

注意：`.env.example` 里可能有示例值或历史残留，修改配置逻辑时以实际代码为准。

## 本项目开发约束

通用条目见第一部分「通用开发约束」，这里只保留本仓库专属的边界。

- 新增或修改功能时，检查角色管理是否需要新增或更新权限。需要授权的功能同步更新后端守卫（包括 API 和智能体工具入口）、`permissions.py` 权限目录、仓库 `data/rbac_policy.csv` 与包内默认策略、前端权限判断，并验证自定义角色授权与拒绝场景；同时保证 `tests/test_rbac_permission_consistency.py` 能扫描到新增守卫。
- Python 导入统一使用 `deepclaw.*` 绝对导入。
- `deepclaw/agents/` 只放 Agent 实现与对应的 `Agent` 子类；Agent 自动发现和注册基础设施放在 `deepclaw/agent_registry.py`。
- 当前 Web 目录已经统一收口到 `web_backend`，不要再新增新的根包 `auth`、`channels`、`management`、`api` 目录。
- 所有数据库操作必须使用 SQLModel 的原生异步功能：`async_sessionmaker` 用 `class_=AsyncSession`（`from sqlmodel.ext.asyncio.session import AsyncSession`），查询用 `await session.exec(select(...))`（`select` 从 `sqlmodel` 导入而非 `sqlalchemy`），结果直接用 `.one()/.first()/.all()` 获取模型实例（不使用 `.scalars()`），写入用 `session.add()` + `commit()` + `refresh()`。

## 前端交互与错误处理规范

### 真实耗时

- 用户可见的总耗时、工具耗时和思考耗时必须以浏览器端时间为准，禁止使用后端返回的时间字段、事件时间戳或推算值。
- 总耗时从用户提交输入、创建 assistant 占位消息时记录 `startedAt`，到收到 `RUN_FINISHED` 或 `RUN_ERROR` 时计算 `duration`；处理过程中按浏览器时间实时递增。
- 工具耗时从浏览器收到 `TOOL_CALL_START` 开始，到收到 `TOOL_CALL_RESULT` 结束，并写回对应 `ToolData.duration`。
- 思考耗时从浏览器收到第一段 reasoning 开始，到该段 reasoning 结束，并写回对应 `ReasoningBlock.duration`。
- 历史消息如果没有保存前端计时数据，不得伪造总耗时或工具耗时，可以隐藏对应耗时。
- 工具执行生命周期使用 `deepclaw_tool_execution_started` 与 `deepclaw_tool_execution_finished` 自定义事件同步准备、运行、成功、失败和取消状态；标准 AG-UI 事件仍是唯一主传输协议，工具耗时仍只由浏览器端 `TOOL_CALL_START` 到 `TOOL_CALL_RESULT` 计算，不采用后端时间字段。

### 即时渲染

- 用户发送请求后必须立即创建 assistant 占位消息并渲染 `ProcessSummary`，不得只显示三点等待态。
- `ProcessSummary` 在 `isProcessing=true` 时，即使还没有 reasoning 或 tool 事件，也必须显示“正在处理中...”并从 `0ms` 开始显示总耗时。
- 三点等待态只允许作为没有 assistant 占位消息时的兜底展示。

### 错误模型

- 前端必须统一使用 `ChatError` 描述错误，字段至少包含 `kind`、`title`、`message`、`status`、`detail`、`retryable`。
- `kind` 必须区分：`http`、`run`、`stream`、`resume`、`unknown`。
- HTTP 错误必须解析响应体中的 `detail`；`RUN_ERROR` 使用事件 `message`；事件流重试耗尽必须标记为 `stream`；恢复失败必须标记为 `resume`。
- 错误展示不得包含堆栈、密钥、内部路径等敏感信息。

### 错误展示

- 错误必须挂在当前 assistant 消息上，不得新增一条普通 AI 文本消息代替错误卡片。
- 错误必须使用可见的红色错误卡片展示，并保留已经收到的 partial content、reasoning 和 tool 数据。
- 错误卡片必须包含错误标题、错误信息、可选 HTTP 状态码、可选后端 `detail` 和重试按钮。
- 发生错误时，右上角状态必须切换为 `error`。
- 4xx 错误默认不自动重试；5xx、408、429 可重试；`RUN_ERROR` 默认可重试。
- 发送失败后的重试必须替换失败的“用户消息 + assistant 消息”消息对，不得重复追加用户消息。
- 恢复失败后的重试必须复用同一 `interruptId`、`status` 和 `payload`。
- 禁止只写 `console.error` 或只弹 Toast；必须有持久可见的错误卡片。

### AG-UI 与 HITL

- Human-in-the-loop 中断必须使用标准 `RUN_FINISHED.outcome` 暴露。
- 恢复必须使用顶层 `resume[]`，每项包含 `interruptId`、`status`、`payload`，禁止继续使用 `forwardedProps.command.resume`。
- 缺少 `interruptId` 时不得静默恢复，必须显示可见错误。

### 前端目录结构

前端组件必须按业务域和职责分层，禁止继续把卡片、弹窗、管理页、工具函数堆在同一个目录或同一个大文件中。目标结构如下：

```text
frontend/components/
  chat/
    ChatInterface.tsx
    ChatView.tsx
    cards/
      ProcessSummary.tsx
      ProcessSummary.module.css
      ToolRunCard.tsx
      ToolCard.tsx
      ToolResultView.tsx
      ToolIcon.tsx
      ToolProcess.module.css
      ReasoningCard.tsx
      ErrorCard.tsx
    interrupt/
      InterruptPanel.tsx
      InterruptArgFields.tsx
    management/
      ChannelManagementView.tsx
      KnowledgeManagementView.tsx
      McpManagementView.tsx
      SkillManagementView.tsx
      UserManagementView.tsx
    shared/
      AccountPanel.tsx
      CreateKnowledgeBaseModal.tsx
      Pagination.tsx
    hooks/
      useChatPageController.ts
      useChatRuntime.ts
      usePageRouting.ts
      useHistorySessions.ts
      useAuthSession.ts
      useKnowledgeManagement.ts
      useMcpConfig.ts
      useSkills.ts
    utils/
      agui.ts
      auth.ts
      toolPresentation.ts
      constants.ts
      slashMenu.ts
      types.ts
      index.ts
```

- 新组件必须放入对应的 `cards/`、`interrupt/`、`management/`、`shared/`、`hooks/` 或 `utils/` 目录，禁止继续新增到旧目录根层。
- 只有页面编排组件可以放在业务域根层；卡片、面板、弹窗、表单块、列表项必须有独立文件和明确目录。
- 同一个组件的样式、测试和工具函数应与其所属模块就近放置；跨模块共享后再提升到 `shared/` 或通用 `ui/`。
- 旧 `chat-interface/` 目录已全部迁移到 `chat/`；禁止再新建该目录或保留兼容副本。
- 页面级状态与副作用放在 `chat/hooks/`，纯工具函数放在 `chat/utils/`；`ChatInterface.tsx` 只保留渲染编排。
- 人工确认与提问界面由 `chat/interrupt/InterruptPanel.tsx` 独立编排，递归参数字段位于 `InterruptArgFields.tsx`，参数转换及审批权限判断位于同目录 `utils.ts`，审批视觉样式由 `InterruptPanel.module.css` 管理。`ChatView.tsx` 只传入中断数据与提交回调。

## 最小验证（本项目命令）

档位划分见第一部分「验证纪律」，这里只给本仓库的具体命令与核对项。

**Python**

修改 Python 文件后，至少运行 Ruff：

```bash
uv run ruff check .
uv run pytest tests -q -n auto
```

只改单个模块时，可先跑对应测试文件：`uv run pytest tests/<相关测试文件>.py -q`。

**前端**

修改前端文件后，至少运行：

```bash
cd frontend
pnpm lint
pnpm build
```

前端测试并行执行（Node test runner 默认按测试文件并行）：

```bash
cd frontend
node --test "tests/*.test.mjs"
```

- 前端重构完成后至少执行 `pnpm lint` 和 `pnpm build`；涉及共享逻辑时补充或更新前端测试。

**文档改动**

不跑构建，但必须基于最新代码核对：

- 路由前缀是否真实存在
- 环境变量名是否与 `settings.py` / `web_backend/channels/config.py` / `web_backend/channels/weixin_clawbot/settings.py` 一致
- 前端托管路径是否仍为 `/`
- 工作区路径是否仍为 `.deepclaw/workspace`

## 当前公开接口事实

- 主入口挂载统一 `agui` 路由，以及 `channels`、技能、知识库等业务路由
- 主入口还挂载 `/api/auth/*` 登录鉴权接口
- 浏览器与渠道统一走 AG-UI Runs：
  - 智能体列表：`GET /api/agui/agents`
  - 创建 Run：`POST /api/agui/runs`，通过顶层 `agentId` 选择通用 Agent 或 RAG Agent
  - 续流/重放：`GET /api/agui/runs/{run_id}/events`
  - 恢复：`POST /api/agui/runs/{run_id}/resume`
  - 取消：`POST /api/agui/runs/{run_id}/cancel`
- 新增 Agent 时只需在 `deepclaw/agents/<name>/agent.py` 中定义 `Agent` 子类，`AgentRegistry.discover()` 会自动加载；不需要修改 Web 路由或集中式 Agent 列表。
- 运行参数（`user_id`、`internet_search`、`deep_thinking`、`mcp_config`、`index_names`、`header_info`）统一存放在 LangGraph state，不再依赖独立 context 模型；RAG 只认 `index_names`，输入框的「知识库」选择器默认全选并直接写入该列表
- 图内的用户身份来自 config：`AgentRunManager` 把 `state.user_id` 写进 `config["configurable"]["langgraph_auth_user"]`，LangGraph 才会构造 `Runtime.server_info`，`runtime.server_info.user.identity` 即可用于按用户隔离 Store 命名空间（节点与工具内一致；取不到时回退 `("filesystem", "default")`）
- Human-in-the-loop 中断通过标准 `RUN_FINISHED.outcome` 暴露，恢复使用顶层 `resume[]`（`interruptId`、`status`、`payload`），不再使用 `forwardedProps.command.resume`
- 卡片 Action 不走独立接口：`POST /api/agui/runs/{run_id}/actions` 已删除，恢复入口只有 `POST /api/agui/runs/{run_id}/resume`，客户端把决策放进顶层 `resume[].payload`（例如 `{"decisions": [...]}`）
- Thread 资源现在记录 `thread_id -> owner_user_id + agent_id`，创建 Run 时会自动创建或校验 Thread 归属
- Thread 索引与 Run/SSE 事件使用独立保留策略；默认 `AGUI_THREAD_RETENTION_SECONDS=0`，聊天历史不会随 Run 的 1 小时保留期被删除
- Thread 接口：`GET /api/agui/threads`、`GET /api/agui/threads/{thread_id}/runs`、`GET /api/agui/threads/{thread_id}/state`、`DELETE /api/agui/threads/{thread_id}`
- `GET /api/agui/threads/{thread_id}/state` 额外返回 `message_created_at`（`message_id -> UTC ISO8601`），由 LangGraph checkpoint 历史推导，不依赖任何消息镜像表
- AG-UI 流式事件可能缺失正文：模型分片把推理与正文放在同一个 chunk 时，`ag_ui_langgraph` 只发推理事件。浏览器与渠道都必须用 `MESSAGES_SNAPSHOT` 兜底：前端在 `handleAgUiEvent` 里用快照补齐 assistant 正文，渠道侧 `AgentClient` 把 `MESSAGES_SNAPSHOT` 转成 `messages_snapshot` 事件、由 `ResponseDispatcher` 在没有任何文本增量时作为回复文本，避免微信收到「没有可发送的回复。」
- 旧的 `/api/agent/get_session_list`、`/api/agent/delete_session`、`/api/agent/get_state` 已移除，统一使用 Thread API。
- 技能管理归属 `/api/agent/skills/*`
- 知识库管理归属 `/api/rag/knowledge-bases/*`
- 渠道管理归属 `/api/channels/*`
- 前端默认以游客模式进入，点击右上角头像会跳转到独立 `/login` 页面进入登录/注册流程；登录和会话校验得到的账号权限会写入一分钟 sessionStorage 快照，进入工作台时优先复用，避免重复请求 `/api/auth/me`；账号切换或直接打开管理员哈希路由时，前端必须按权限 replace 到默认聊天页，禁止普通用户停留在用户、角色、MCP、模型、技能或无权限任务页；`GET /api/auth/config` 公开返回 `allow_guest`、`allow_registration`，前端据此决定未登录跳转、注册入口与游客卡片展示。`ALLOW_GUEST_ACCESS=False` 时匿名请求统一返回 401 并跳转 `/login?next=...`，`AUTH_ALLOW_REGISTRATION=False` 时注册接口直接拒绝且登录页隐藏注册入口。
- 登录连续失败达到 `AUTH_LOGIN_MAX_ATTEMPTS` 后按 `AUTH_LOGIN_LOCK_MINUTES` 临时锁定；失败计数与锁定时间存放在 `authuser.failed_login_attempts` / `authuser.locked_until`，旧库启动时自动补列。公网部署的反代示例位于 `deploy/openresty/deepclaw.conf`（限流、上传体积、SSE 关缓冲、WebSocket 升级、安全响应头、版本头隐藏和 `access.jsonl` 网关日志，HTTPS 监听片段由 `deploy/deploy.sh` 按 `GATEWAY_HTTPS_ENABLED` 生成到 `deploy/openresty/https.listen.conf`）。网关公开 `GET /healthz` 返回 `{"status":"ok"}`；后端 `GET /health` 仅供容器网络内部探活，外部统一返回 404。CSP 当前使用 `Content-Security-Policy-Report-Only`，确认 Next.js、SSE、文件预览和 WebSocket 无违规后再改为强制策略；Permissions-Policy 放行自有页面麦克风与剪贴板写入，为录音功能保留。
- 系统日志与使用统计：`GET /api/system/logs`、`GET /api/system/process-logs`、`/process-logs/live`、`/process-logs/meta` 由 `logs.view` 控制；`POST /api/system/client-errors` 仅要求登录；`GET /api/system/usage/overview`、`GET /api/system/usage/accounts` 由 `system.usage.view` 控制；`POST /api/system/usage/heartbeat` 仅要求登录。
- SSO：`GET /api/auth/config` 额外返回 `sso_enabled` 与 `sso_providers`（仅启用的提供方）；`GET /api/auth/sso/{code}/start`、`GET /api/auth/sso/{code}/callback` 为公开流程；`GET/POST /api/auth/sso/config*` 由 `sso.manage` 控制。`sso_providers` 中的 `client_secret` 明文存库（按当前决策），接口只返回 `****末四位`；回调令牌通过 URL fragment 传给登录页，SSO 会话状态由签名 Cookie 承载。
- 知识库读写统一要求登录：`/api/rag/knowledge-bases/*` 的写接口与读接口使用同一个归属解析（取当前登录用户的 ID）。前端能力由 `getActorCapabilities()` 推导：登录用户若服务端返回 `permissions`，则按其中是否包含对应路径动作为准，未返回权限列表（旧后端）时回退为可用
- 账号以 `username` 作为唯一登录标识（归一化为小写），`email` 改为可空的可选资料字段，不参与登录；旧库升级时会把存量 `email` 回填为 `username` 并放宽 `email` 的 NOT NULL 约束。首次启动若无管理员，按 `AUTH_ADMIN_USERNAME` / `AUTH_ADMIN_PASSWORD` 自举；代码中的管理员密码默认为空。创建账号、注册和重置密码统一要求至少 12 位、至少三类字符，并拒绝常见弱口令、连续字符、字符重复度过高和包含账号名的口令。
- 认证是不透明令牌（`la_` + 随机串，`sha256` 后入库），不是 JWT；`AuthStore.get_actor_by_token()` 刷新 `last_used_at` 时按 `ACCESS_TOKEN_LAST_USED_THROTTLE`（60 秒）节流，同一令牌在窗口内重复校验不会写库，这是刻意的性能设计，不是漏写
- `auth`、`rbac`、`channels`、`devices`、`knowledge_bases` 元数据默认优先使用 `DATABASE_URL`；未配置时统一回退到 `DEEPCLAW_HOME` 下的 SQLite（默认 `deepclaw.db`），并在默认初始化路径上兼容导入历史分库的 SQLite 数据

## 文档协作原则（本项目）

- `README.md` 面向中文外部使用者，优先写“怎么跑、怎么调、有哪些公开能力”。
- `README_EN.md` 是 `README.md` 的英文翻译，保持内容同步；修改中文版后应同步更新英文版。
- `AGENTS.md` 面向仓库协作方，优先写“代码怎么组织、改哪里、怎么验证、有哪些边界”；可迁移到其它项目的通用规范统一放在第一部分。
- 通用文档分层、待办落点与“先不做但记录清楚”的规则见第一部分「文档体系」，本节不重复。

## 2026-06 Channels 补充事实

- `deepclaw/web_backend/channels/models.py` 现在新增统一的 `ChannelBinding` 模型，用来承载多用户 IM 绑定的凭据、配置和运行态。
- `deepclaw/web_backend/channels/store.py` 现在同时负责 `ChannelBinding` 的 CRUD；新渠道优先复用 `upsert_binding()`，不要重复造绑定存储。
- `deepclaw/web_backend/channels/runtime_manager.py` 是统一 runtime task 管理入口；长连接或轮询型渠道优先接这里。
- `deepclaw/web_backend/channels/feishu/` 现在已包含 `settings.py`、`client.py`、`adapter.py`、`runtime.py`、`router.py`，并以多用户 long connection 为主。
- `deepclaw/web_backend/channels/weixin_clawbot/` 仍保留二维码登录和轮询实现，但绑定信息会同步写入统一 `ChannelBinding`，后续扩展应优先面向 binding。
- `deepclaw/web_backend/channels/lifespan.py` 统一启动已保存的 Feishu / Weixin runtime 和待处理消息恢复器；`weixin_clawbot/lifespan.py` 只提供微信启停函数，微信不再单独维护 task 表。
- 渠道层的多用户边界现在以 `binding_id` 为核心；涉及会话隔离时必须把 binding 维度带上，避免不同绑定实例复用同一条渠道会话。
## 2026-06-10 IM 绑定中心补充事实

- `deepclaw/web_backend/channels/store.py` 现在同时支持 `create_binding()`、`update_binding()`、`list_bindings()`、`delete_binding()`；新代码不要再把“每个用户每个渠道只能有一个绑定”写死。
- `deepclaw/web_backend/channels/bindings_router.py` 提供统一的 `/api/channels/bindings` 列表接口；普通用户默认看自己的绑定，管理员可切 `scope=all` 查看全量绑定。
- `deepclaw/web_backend/channels/feishu/router.py` 的绑定接口只有 `/feishu/bindings` 与 `/feishu/bindings/{binding_id}`，另保留事件回调 `/feishu/events`；旧的 `/feishu/users/{user_id}/binding`（GET/POST/DELETE）与 `/feishu/users` 兼容路径已删除。
- `deepclaw/web_backend/channels/weixin_clawbot/router.py` 只提供按绑定 ID 的路径：
  - `/weixin-clawbot/bindings`
  - `/weixin-clawbot/bindings/{binding_id}/qrcode`
  - `/weixin-clawbot/bindings/{binding_id}/qrcode/status`
  - `/weixin-clawbot/bindings/{binding_id}`
  - `/weixin-clawbot/poll`
  旧的 `/weixin-clawbot/qrcode`、`/weixin-clawbot/qrcode/status`、`/weixin-clawbot/users`、`/weixin-clawbot/users/{user_id}`、`/weixin-clawbot/users/{user_id}/qrcode` 兼容路径已删除。
- 渠道只保留一条绑定入口：统一列表走 `GET /api/channels/bindings`（`scope=my|all`），创建/删除走各渠道的 `/bindings`。不要再新增按 `user_id` 寻址的兼容路由。
- `deepclaw/web_backend/channels/weixin_clawbot/state.py` 仍保留 `weixin_clawbot_user_state_key()` / `weixin_clawbot_user_id_from_state_key()`：历史库里存在 `user:<user_id>` 形式的 runtime 记录，启动时仍会按它们拉起 runtime，这属于存量数据兼容层，不是可删的路由残留。
- `deepclaw/web_backend/channels/weixin_clawbot/runtime.py` 与 `deepclaw/web_backend/channels/weixin_clawbot/lifespan.py` 现在支持按 `binding_id` 启停 runtime；同一系统用户下的多个微信绑定不能复用同一个 runtime 或同一条渠道会话。
- 前端 `frontend/components/chat/management/ChannelManagementView.tsx` 是统一绑定中心，包含：
  - `我的绑定`
  - `全部绑定`（`scope=all`，仅管理员可见）
  - 微信绑定管理
  - 飞书绑定管理

## 渠道消息可靠性约束

- `channel_jobs` 是新消息执行与投递状态的事实来源；历史 `channel_message_records` 仅用于升级后的保守去重，不能从旧记录猜测 Run ID 后重跑。
- 创建 Run 前持久化随机 `run_id` 和稳定消息标识；断流、进程重启均恢复同一 Run。缺少原 Run 时标为 `uncertain`，禁止自动创建替代 Run，以免重复工具副作用。
- Agent 的 `RUN_FINISHED` / 中断 / `RUN_ERROR` 必须显式识别；SSE EOF 不代表执行成功。`completed` 结果的投递重试不得调用 Agent。
- 任务租约默认 60 秒，每 20 秒续租；续租失败取消旧处理，恢复器每 5 秒扫描，最多同时处理 8 个不同会话。绑定删除或停用会被连接监管器感知；多实例必须共享元数据数据库及 Runs/检查点存储。
- 渠道发送使用稳定投递标识或更新已有回复；无安全重试依据的发送结果标为 `uncertain`，由用户在渠道管理页核对后结束。远端平台的幂等有效期仍是能力边界。
- `GET /api/channels/jobs?scope=my|all` 查询任务；`POST /api/channels/jobs/{job_id}/actions` 接收 `retry_delivery` 或 `close`。后者只结束异常任务并记录核对者，不重新执行工具。前端 `ChannelJobPanel.tsx` / `useChannelJobs.ts` 负责展示和操作。
- 钉钉发送仍未实现，适配器必须显式失败，禁止返回随机消息 ID 伪造投递成功。
- 上线、回退及故障核对流程见 `docs/channel-reliability.md`；本次新增两张独立表，不修改已有绑定和会话表结构。

## 待办指针

- TODO-20261216-01：观察浏览器违规报告后启用强制 CSP；未获明确授权前不要开工，详见 `docs/待办事项.md`。新增待办必须先写入 `docs/待办事项.md`（编号、状态、现状、缺口与最小设计、验收标准），这里只保留指针。
- TODO-20261229-01：通用后台工具/子代理异步执行与父流通知展示（进行中）；未获明确授权前不要扩展为空闲自动唤醒、完整 Agent Server 或 LangGraph TS 客户端兼容，详见 `docs/待办事项.md`。
