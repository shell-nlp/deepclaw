from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from deepclaw.constant import HOME_PATH
from deepclaw.settings import settings
from deepclaw.utils.db import database_backend, make_async_url


supported_database_backends = {"postgresql", "sqlite"}


def resolve_database_url() -> str:
    """解析统一数据库连接地址。

    Args:
        无。

    Returns:
        配置的数据库 URL；未配置时返回 DEEPCLAW_HOME/deepclaw.db 的 SQLite URL。

    Raises:
        ValueError: URL 无效或当前版本不支持该数据库类型时抛出。
    """
    if settings.DATABASE_URL:
        backend = database_backend(settings.DATABASE_URL)
        if backend not in supported_database_backends:
            raise ValueError("DATABASE_URL 当前仅支持 PostgreSQL 和 SQLite。")
        path = sqlite_db_path_from_url(settings.DATABASE_URL)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        return settings.DATABASE_URL
    path = (Path(HOME_PATH) / "deepclaw.db").resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path.as_posix()}"


def sqlite_db_path_from_url(db_url: str) -> Path | None:
    """从 SQLAlchemy URL 中提取 SQLite 文件路径。

    Args:
        db_url: 数据库 URL。

    Returns:
        SQLite 文件绝对路径；非 SQLite 或内存数据库时返回 None。
    """
    try:
        url = make_url(make_async_url(db_url))
    except (ArgumentError, ValueError):
        return None
    if url.get_backend_name() != "sqlite":
        return None
    database = url.database
    if not database or database == ":memory:":
        return None
    return Path(database).expanduser().resolve()


def require_sqlite_database_path(db_url: str) -> Path:
    """获取 SQLite 文件路径，不支持内存数据库。

    Args:
        db_url: SQLite 数据库 URL。

    Returns:
        用于持久化的 SQLite 文件绝对路径。

    Raises:
        RuntimeError: DATABASE_URL 未指向持久化 SQLite 文件时抛出。
    """
    path = sqlite_db_path_from_url(db_url)
    if path is None:
        raise RuntimeError("SQLite 的 DATABASE_URL 必须指向持久化文件，不支持 :memory:。")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def should_import_home_sqlite(*, filename: str, target_db_url: str) -> Path | None:
    """判断是否需要从 DEEPCLAW_HOME 的旧 SQLite 文件导入数据。

    Args:
        filename: 旧数据库文件名。
        target_db_url: 当前目标数据库 URL。

    Returns:
        需要导入的旧文件路径；目标已是 SQLite 时返回 None。
    """
    source_path = Path(HOME_PATH).joinpath(filename).resolve()
    if not source_path.exists():
        return None
    target_path = sqlite_db_path_from_url(target_db_url)
    if target_path is not None:
        return None
    return source_path