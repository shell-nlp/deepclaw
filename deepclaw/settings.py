from typing import Any, Literal

from dotenv import find_dotenv, load_dotenv
from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 获取.env文件路径（Docker 下 env 变量由 compose 注入，不需要 .env 文件）
env_path = find_dotenv(filename=".env", raise_error_if_not_found=False)

# 若存在 .env 文件，将其内容加载到环境变量中
if env_path:
    load_dotenv(env_path)


class Settings(BaseSettings):
    # 服务监听配置
    HOST: str = "0.0.0.0"
    PORT: int = 7869
    LOCAL_HOST: str = "http://localhost:7869"

    # openAI api_base 和 api_key配置；留空时由前端模型目录配置
    OPENAI_API_BASE: str = ""
    CHAT_MODEL_NAME: str = ""

    # Chat模型配置；留空时由前端模型目录配置
    OPENAI_API_KEY: str = ""
    # 模型上下文窗口长度，用于按 80% 阈值触发摘要；按实际部署模型调整。
    MODEL_CONTEXT_WINDOW: int = Field(default=128000, ge=1)

    # Embedding模型配置；留空时由前端模型目录配置
    EMBEDDING_MODEL_NAME: str = ""

    # elasticsearch配置
    ES_URL: str | None = None
    ES_URSR: str | None = None
    ES_PWD: str | None = None

    # Tavily API Key 配置
    TAVILY_API_KEY: str | None = None

    # 使用沙盒配置
    BACKEND_TYPE: Literal["local_shell", "store", "opensandbox", "cube_sandbox"] = "local_shell"
    # 新对话默认运行模式；已创建会话仍固定使用创建时的模式。
    AGENT_RUNTIME_MODE: Literal["standard", "deep"] = "standard"

    # 深度模式是否启用 DeepClaw 原生后台工具运行时。
    BACKGROUND_TASKS_ENABLED: bool = True
    # 单个后台任务最长执行秒数；超时后标记为 timeout。
    BACKGROUND_TASK_TIMEOUT_SECONDS: int = Field(default=1800, ge=1, le=86400)
    # 单进程同时执行的后台任务上限。
    BACKGROUND_TASK_MAX_CONCURRENT: int = Field(default=8, ge=1, le=64)
    # 进程内后台任务刷新数据库租约心跳的间隔秒数。
    BACKGROUND_TASK_HEARTBEAT_SECONDS: int = Field(default=10, ge=1, le=300)
    # 启动恢复只取消心跳早于该秒数的遗留任务，避免多 worker 互相关闭活跃任务。
    BACKGROUND_TASK_RECOVERY_STALE_SECONDS: int = Field(default=30, ge=5, le=3600)
    # 后台任务结果写入存储并注入模型上下文的最大字符数。
    BACKGROUND_TASK_RESULT_MAX_CHARS: int = Field(default=20000, ge=100, le=200000)
    # 统一数据库配置；支持 PostgreSQL 与 SQLite 的 SQLAlchemy URL，旧 PG_* 变量兼容读取。
    DATABASE_URL: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DATABASE_URL", "PG_DATABASE_URL"),
    )
    DATABASE_SCHEMA: str | None = Field(
        default=None,
        pattern=r"^([a-z_][a-z0-9_]{0,62})?$",
        validation_alias=AliasChoices("DATABASE_SCHEMA", "PG_DATABASE_SCHEMA"),
    )
    DATABASE_MANAGED_MIGRATIONS: bool = Field(
        default=False,
        validation_alias=AliasChoices("DATABASE_MANAGED_MIGRATIONS", "PG_DATABASE_MANAGED_MIGRATIONS"),
    )
    # LangGraph 检查点与长期记忆各自使用连接池；按单 worker 并发量调整，SQLite 不使用连接数参数。
    DATABASE_AGENT_POOL_MIN_SIZE: int = Field(
        default=2,
        ge=1,
        le=50,
        validation_alias=AliasChoices("DATABASE_AGENT_POOL_MIN_SIZE", "PG_AGENT_POOL_MIN_SIZE"),
    )
    DATABASE_CHECKPOINTER_POOL_MAX_SIZE: int = Field(
        default=20,
        ge=1,
        le=100,
        validation_alias=AliasChoices("DATABASE_CHECKPOINTER_POOL_MAX_SIZE", "PG_CHECKPOINTER_POOL_MAX_SIZE"),
    )
    DATABASE_STORE_POOL_MAX_SIZE: int = Field(
        default=20,
        ge=1,
        le=100,
        validation_alias=AliasChoices("DATABASE_STORE_POOL_MAX_SIZE", "PG_STORE_POOL_MAX_SIZE"),
    )
    DATABASE_AGENT_POOL_TIMEOUT_SECONDS: float = Field(
        default=30,
        ge=1,
        le=300,
        validation_alias=AliasChoices("DATABASE_AGENT_POOL_TIMEOUT_SECONDS", "PG_AGENT_POOL_TIMEOUT_SECONDS"),
    )
    SYSTEM_LOG_BACKEND: Literal["file"] = "file"
    SYSTEM_LOG_DIR: str | None = None
    SYSTEM_LOG_RETENTION_DAYS: int = Field(default=15, ge=1, le=90)
    # 默认 sqlite：单文件 sqlite-vec，无需任何中间件；也可选 pgsql / elasticsearch / none
    VECTOR_STORE_BACKEND: Literal["elasticsearch", "pgsql", "sqlite", "none"] = "sqlite"
    # sqlite-vec 数据库文件路径；留空时落在 HOME_PATH/vector.db
    SQLITE_VECTOR_DB_PATH: str | None = None
    LANGSMITH_API_KEY: str | None = None

    # 对象存储配置：默认本地，显式选择 minio 或 rustfs 时才连接远端 S3 服务。
    OBJECT_STORAGE_PROVIDER: Literal["local", "minio", "rustfs"] = "local"
    LOCAL_STORAGE_ROOT: str | None = None
    MINIO_ENDPOINT_URL: str | None = None
    MINIO_ACCESS_KEY: str | None = None
    MINIO_SECRET_KEY: str | None = None
    MINIO_SERVICE_ADDRESSES: str | None = None
    RUSTFS_ENDPOINT_URL: str | None = None
    RUSTFS_ACCESS_KEY: str | None = None
    RUSTFS_SECRET_KEY: str | None = None
    RUSTFS_SERVICE_ADDRESSES: str | None = None

    # 单个服务实例同时处理的知识文件数；PDF 解析和索引会占用 CPU 与模型服务。
    KNOWLEDGE_UPLOAD_WORKERS: int = Field(default=2, ge=1, le=8)

    # RAG 检索最终交给模型的切片数量；单路候选量为 max(RAG_TOP_K * 4, 20)。
    RAG_TOP_K: int = Field(default=15, ge=1, le=100)

    # 是否使用copilotkit 的ag-ui 组件供前端使用
    USE_COPILOTKIT: bool = False

    # 是否支持工具搜索功能,（与 Claude Code 保持一致）
    USE_TOOL_SEARCH: bool = False

    # MCP 服务配置。不同发布版本可通过环境变量 MCP_CONFIG 注入 JSON 配置。
    MCP_CONFIG: dict[str, Any] = Field(default_factory=dict)

    # 是否发现并入宿主上下文 MCP Skills；默认关闭，避免未预期的目录连接。
    MCP_SKILLS_ENABLED: bool = False

    # AG-UI Run 存储与过期清理配置
    AGUI_RUN_RETENTION_SECONDS: int = Field(default=3600, ge=60)
    # Thread 元数据保留秒数；0 表示只允许用户显式删除，不自动过期。
    AGUI_THREAD_RETENTION_SECONDS: int = Field(default=0, ge=0)
    AGUI_RUN_MAX_EVENTS: int = Field(default=2000, ge=100)
    AGUI_RUN_CLEANUP_INTERVAL_SECONDS: int = Field(default=60, ge=10)
    AGUI_RUN_POLL_INTERVAL_SECONDS: float = Field(default=0.5, ge=0.1)
    # LangGraph 官方默认值。显式传入以覆盖 AG-UI 通过 LangChain Core 补入的 25。
    AGUI_RUN_RECURSION_LIMIT: int = Field(default=10_007, ge=1)


    # opensandbox 配置
    OPEN_SANDBOX_CODE_INTERPRETER_IMAGE: str = (
        "sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/code-interpreter:v1.1.0"
    )

    # CubeSandbox（E2B 兼容 API）配置
    CUBE_SANDBOX_API_URL: str = "http://127.0.0.1:3000"
    # 本地部署可使用任意占位值，与 CubeSandbox 的 E2B_API_KEY 保持一致
    CUBE_SANDBOX_API_KEY: str = "e2b_000000"
    # CubeSandbox 模板 ID，需先在 CubeSandbox 中创建
    CUBE_SANDBOX_TEMPLATE: str = ""
    # CubeSandbox 的空闲回收窗口，活动会续期
    CUBE_SANDBOX_TIMEOUT_SECONDS: int = Field(default=1800, ge=60, le=86400)
    # 单条命令默认超时
    CUBE_SANDBOX_COMMAND_TIMEOUT_SECONDS: int = Field(default=600, ge=1, le=86400)
    # 关闭后不挂载用户 volume；沙箱仍相互隔离，但回收后文件不保留
    CUBE_SANDBOX_USE_VOLUMES: bool = True

    # RBAC 授权模型与策略文件；都留空时使用包内默认策略，配置时两者必须同时提供
    RBAC_MODEL_PATH: str = ""
    RBAC_POLICY_PATH: str = ""
    # 是否把策略存到数据库；关闭时直接读取策略文件
    RBAC_STORE_ENABLED: bool = True

    # 首次启动自举管理员；密码留空时不自动创建管理员，部署配置应设置强口令。
    AUTH_ADMIN_USERNAME: str = "deepclaw"
    AUTH_ADMIN_PASSWORD: str = ""
    AUTH_TOKEN_EXPIRE_DAYS: int = 1
    # 是否开放公开注册；默认关闭，账号由管理员创建
    AUTH_ALLOW_REGISTRATION: bool = False
    # 连续登录失败达到阈值后锁定账号的分钟数
    AUTH_LOGIN_MAX_ATTEMPTS: int = Field(default=5, ge=1)
    AUTH_LOGIN_LOCK_MINUTES: int = Field(default=15, ge=1)

    # 允许的跨域来源，逗号分隔；默认允许所有来源，通配模式不启用浏览器凭据。
    CORS_ALLOW_ORIGINS: str = "*"

    # SSO（OIDC）：身份提供方配置存数据库，由系统管理界面维护。
    # 这里只保留安全边界与全局策略，避免出现文件与数据库两份配置。
    SSO_ENABLED: bool = False
    # state 签名密钥，启用 SSO 时必填且至少 32 字符
    SSO_STATE_SECRET: str = ""
    SSO_STATE_TTL_SECONDS: int = Field(default=600, ge=60, le=3600)
    # 首次登录自动建号；关闭时只允许管理员预先开通的账号
    SSO_AUTO_CREATE: bool = True
    SSO_DEFAULT_ROLE: str = "user"
    # 对外访问根地址，例如 https://deepclaw.example.com；留空时使用当前请求地址
    SSO_REDIRECT_BASE: str = ""
    SSO_HTTP_TIMEOUT_SECONDS: float = Field(default=10, ge=1, le=60)
    # 仅在数据库为空时导入一次，之后以数据库为准
    SSO_PROVIDERS_SEED: str = ""

    # 图表访问地址前缀，可填自定义路径前缀；为空时返回相对路径 /api/charts/xxx.png
    CHART_PUBLIC_URL: str = ""
    # 图表对象保留时长和数量上限，避免对象存储中的图表无限增长
    CHART_RETENTION_HOURS: int = Field(default=24, ge=1, le=720)
    CHART_MAX_FILES: int = Field(default=1_000, ge=1, le=10_000)

    model_config = SettingsConfigDict(
        env_file=env_path or None,
        env_file_encoding="utf-8",
        extra="ignore",  # 改为ignore，允许额外环境变量
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def _validate_cube_sandbox_settings(self):
        """CubeSandbox 模式必须在启动时具备连接信息和模板。"""
        if self.BACKEND_TYPE != "cube_sandbox":
            return self
        if not self.CUBE_SANDBOX_API_URL.strip():
            raise ValueError(
                "BACKEND_TYPE=cube_sandbox 时必须配置 CUBE_SANDBOX_API_URL"
            )
        if not self.CUBE_SANDBOX_TEMPLATE.strip():
            raise ValueError(
                "BACKEND_TYPE=cube_sandbox 时必须配置 CUBE_SANDBOX_TEMPLATE"
            )
        return self


def get_settings() -> Settings:
    return Settings()


settings = get_settings()

if __name__ == "__main__":
    print(settings.CHAT_MODEL_NAME)
