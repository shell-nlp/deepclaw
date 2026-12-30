"""异步数据库连接工具。"""

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from deepclaw.settings import settings


def database_backend(db_url: str) -> str:
    """判断 SQLAlchemy 数据库 URL 对应的数据库类型。

    Args:
        db_url: 数据库连接地址。

    Returns:
        标准化后的数据库类型，例如 sqlite 或 postgresql。

    Raises:
        ValueError: URL 无法被 SQLAlchemy 解析时抛出。
    """
    try:
        backend = make_url(db_url).get_backend_name()
    except ArgumentError as exc:
        raise ValueError("DATABASE_URL 必须使用有效的 SQLAlchemy 数据库地址。") from exc
    return "postgresql" if backend == "postgres" else backend


def uses_managed_database(db_url: str | None) -> bool:
    """判断连接是否使用由发布任务迁移的统一数据库。

    Args:
        db_url: 存储组件的数据库地址。

    Returns:
        当前存储是否跳过运行期建表。
    """
    configured_url = settings.DATABASE_URL
    if not db_url or not configured_url or not settings.DATABASE_MANAGED_MIGRATIONS:
        return False
    return make_async_url(db_url) == make_async_url(configured_url)


def create_metadata_tables(connection: Connection) -> None:
    """为开发库创建 SQLModel 元数据表。

    Args:
        connection: 调用方当前的建表连接。
    """
    SQLModel.metadata.create_all(connection)


def postgres_server_settings(db_url: str) -> dict[str, str]:
    """为应用的 PostgreSQL 连接配置 schema。

    Args:
        db_url: 原始数据库 URL。

    Returns:
        连接参数中的 PostgreSQL server_settings。
    """
    schema = settings.DATABASE_SCHEMA or ("public" if uses_managed_database(db_url) else None)
    if schema and database_backend(db_url) == "postgresql":
        return {"search_path": f'"{schema}"'}
    return {}


def postgres_libpq_url(db_url: str) -> str:
    """把 SQLAlchemy PostgreSQL URL 转换为 libpq 连接 URL。

    Args:
        db_url: PostgreSQL 数据库 URL。

    Returns:
        移除驱动后缀后的 postgresql:// 连接地址。
    """
    if database_backend(db_url) != "postgresql":
        raise ValueError("该操作要求 PostgreSQL 类型的 DATABASE_URL。")
    return make_url(db_url).set(drivername="postgresql").render_as_string(hide_password=False)


def postgres_conninfo(db_url: str, *, include_public: bool = False) -> str:
    """生成 psycopg 连接参数，保留连接串已有选项。

    Args:
        db_url: 原始 PostgreSQL URL。
        include_public: 是否让向量连接同时查找 public 中的扩展。

    Returns:
        可供 psycopg 使用的连接参数。
    """
    try:
        plain_url = postgres_libpq_url(db_url)
    except (ArgumentError, ValueError) as exc:
        raise ValueError("PostgreSQL 连接地址无效。") from exc
    search_path = postgres_server_settings(plain_url).get("search_path")
    if not search_path:
        return plain_url
    if include_public:
        search_path += ",public,paradedb"
    options = conninfo_to_dict(plain_url).get("options", "")
    return make_conninfo(plain_url, options=f"{options} -csearch_path={search_path}".strip())


def make_async_url(db_url: str) -> str:
    """把同步数据库 URL 转换为异步驱动 URL。

    Args:
        db_url: 原始数据库 URL。

    Returns:
        适配 aiosqlite 或 asyncpg 的异步 URL；其他数据库类型保持原值。
    """
    url = make_url(db_url)
    backend = database_backend(db_url)
    if backend == "sqlite":
        return url.set(drivername="sqlite+aiosqlite").render_as_string(hide_password=False)
    if backend == "postgresql":
        return url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)
    return db_url


def create_async_engine_from_url(db_url: str, echo: bool = False, poolclass=None):
    """按数据库类型创建异步 SQLAlchemy 引擎。

    Args:
        db_url: 原始数据库 URL。
        echo: 是否输出 SQL 日志。
        poolclass: 可选 SQLAlchemy 连接池类型。

    Returns:
        已配置连接参数的异步引擎。
    """
    async_db_url = make_async_url(db_url)
    backend = database_backend(db_url)
    connect_args = {"check_same_thread": False} if backend == "sqlite" else {}
    engine_kwargs = {"echo": echo, "connect_args": connect_args}
    if poolclass is not None:
        engine_kwargs["poolclass"] = poolclass
    if backend == "postgresql":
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