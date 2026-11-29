"""异步数据库连接工具。"""

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from deepclaw.settings import settings


def uses_managed_postgres(db_url: str | None) -> bool:
    """判断连接是否使用由发布任务迁移的业务库。

    Args:
        db_url: 存储组件的数据库地址。
    """
    return bool(
        db_url and settings.PG_DATABASE_MANAGED_MIGRATIONS
        and make_async_url(db_url) == make_async_url(settings.PG_DATABASE_URL or "")
    )


def create_metadata_tables(connection: Connection) -> None:
    """为开发库创建 ORM 表，PostgreSQL 检查点表由 LangGraph 管理。

    Args:
        connection: 调用方当前的建表连接。
    """
    tables = SQLModel.metadata.sorted_tables
    if connection.dialect.name == "postgresql":
        tables = [table for table in tables if table.name != "checkpoints"]
    SQLModel.metadata.create_all(connection, tables=tables)


def postgres_server_settings(db_url: str) -> dict[str, str]:
    """为应用的 PostgreSQL 连接配置 schema。

    Args:
        db_url: 原始数据库 URL。
    """
    schema = settings.PG_DATABASE_SCHEMA or ("public" if uses_managed_postgres(db_url) else None)
    if schema and db_url.startswith(("postgresql:", "postgresql+asyncpg:")):
        return {"search_path": f'"{schema}"'}
    return {}


def postgres_conninfo(db_url: str, *, include_public: bool = False) -> str:
    """生成 psycopg 连接参数，保留连接串已有选项。

    Args:
        db_url: 原始 PostgreSQL URL。
        include_public: 是否让向量连接同时查找 public 中的扩展。
    """
    db_url = db_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    search_path = postgres_server_settings(db_url).get("search_path")
    if not search_path:
        return db_url
    if include_public:
        search_path += ",public,paradedb"
    options = conninfo_to_dict(db_url).get("options", "")
    return make_conninfo(db_url, options=f"{options} -csearch_path={search_path}".strip())

def make_async_url(db_url: str) -> str:
    """把同步数据库 URL 转换为异步驱动 URL。

    Args:
        db_url: 原始数据库 URL。

    Returns:
        适配 aiosqlite 或 asyncpg 的异步 URL。
    """
    if db_url.startswith("sqlite"):
        return "sqlite+aiosqlite:" + db_url[len("sqlite:"):]
    if db_url.startswith("postgresql:"):
        return "postgresql+asyncpg:" + db_url[len("postgresql:"):]
    return db_url


def create_async_engine_from_url(db_url: str, echo: bool = False, poolclass=None):
    """按数据库类型创建异步 SQLAlchemy 引擎。

    Args:
        db_url: 原始数据库 URL。
        echo: 是否输出 SQL 日志。

    Returns:
        已配置连接参数的异步引擎。
    """
    async_db_url = make_async_url(db_url)
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine_kwargs = {"echo": echo, "connect_args": connect_args}
    if poolclass is not None:
        engine_kwargs["poolclass"] = poolclass
    if db_url.startswith("postgresql"):
        engine_kwargs.update(pool_pre_ping=True, pool_recycle=1800)
        server_settings = postgres_server_settings(db_url)
        if server_settings:
            connect_args["server_settings"] = server_settings
    engine = create_async_engine(async_db_url, **engine_kwargs)
    return engine


def build_async_sessionmaker(engine):
    """基于异步引擎创建 SQLModel 会话工厂。

    Args:
        engine: SQLAlchemy 异步引擎。

    Returns:
        使用 AsyncSession 的会话工厂。
    """
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
