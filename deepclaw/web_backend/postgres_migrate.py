"""发布前迁移 PostgreSQL，并在生产进程启动时核对版本。"""

import asyncio
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from langgraph.checkpoint.postgres.base import MIGRATIONS as CHECKPOINT_MIGRATIONS
from langgraph.store.postgres.base import MIGRATIONS as STORE_MIGRATIONS
from psycopg import connect
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection
from sqlalchemy.pool import NullPool

from deepclaw.settings import settings
from deepclaw.utils.db import database_backend, postgres_conninfo
from deepclaw.web_backend.postgres_bootstrap import initialize_postgres


def _postgres_database_url() -> str:
    """读取并校验 PostgreSQL 专用迁移使用的 DATABASE_URL。

    Args:
        无。

    Returns:
        PostgreSQL 类型的 DATABASE_URL。

    Raises:
        RuntimeError: 未配置或不是 PostgreSQL 类型的 DATABASE_URL 时抛出。
    """
    database_url = settings.DATABASE_URL
    if not database_url:
        raise RuntimeError("PostgreSQL 迁移要求设置 PostgreSQL 类型的 DATABASE_URL。")
    if database_backend(database_url) != "postgresql":
        raise RuntimeError("PostgreSQL 迁移当前只支持 PostgreSQL 类型的 DATABASE_URL。")
    return database_url


def _migration_config() -> Config:
    """定位随应用版本分发的 Alembic 迁移。"""
    config = Config(attributes={"schema": settings.DATABASE_SCHEMA or "public"})
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    return config


def _check_langgraph(conn: Connection) -> None:
    """确认 LangGraph 表的迁移号与当前依赖一致。

    Args:
        conn: 已固定应用 schema 的数据库连接。
    """
    for table, migrations in (
        ("checkpoint_migrations", CHECKPOINT_MIGRATIONS), ("store_migrations", STORE_MIGRATIONS)
    ):
        versions = set(conn.exec_driver_sql(f"SELECT v FROM {table}").scalars())
        if versions != set(range(len(migrations))):
            raise RuntimeError(f"{table} 与当前 LangGraph 不兼容，请为依赖版本补充迁移。")
    conn.exec_driver_sql("SELECT parent_checkpoint_id, type, metadata FROM checkpoints LIMIT 0")


def repair_dev_checkpoints(database_conninfo: str) -> None:
    """在 LangGraph 初始化之前修复开发库中的历史空检查点表。

    Args:
        database_conninfo: 包含运行时 schema 搜索路径的 PostgreSQL 连接参数。
    """
    ddl = Path(__file__).with_name("migrations") / "repair_legacy_checkpoints.sql"
    with connect(database_conninfo, connect_timeout=5) as conn:
        conn.execute("SET LOCAL lock_timeout TO '15s'")
        conn.execute(ddl.read_text(encoding="utf-8"))


def _run(*, upgrade: bool) -> None:
    """在指定 schema 中执行迁移或只读检查版本。

    Args:
        upgrade: 是否应用迁移。
    """
    database_url = _postgres_database_url()
    config = _migration_config()
    schema = config.attributes["schema"]
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: connect(postgres_conninfo(database_url), connect_timeout=5),
        poolclass=NullPool,
    )
    try:
        with engine.begin() as conn:
            quote = conn.dialect.identifier_preparer.quote_identifier
            conn.exec_driver_sql(f"SET LOCAL search_path TO {quote(schema)}")
            if upgrade:
                conn.exec_driver_sql("SET LOCAL lock_timeout TO '15s'")
                conn.exec_driver_sql("SET LOCAL statement_timeout TO '15min'")
                conn.exec_driver_sql(
                    "SELECT pg_advisory_xact_lock(hashtext('deepclaw:alembic'), hashtext(current_schema()))"
                )
                config.attributes["connection"] = conn
                command.upgrade(config, "head")
            migration_context = MigrationContext.configure(conn, opts={"version_table_schema": schema})
            expected = tuple(ScriptDirectory.from_config(config).get_heads())
            actual = migration_context.get_current_heads()
            if actual != expected:
                raise RuntimeError(
                    f"PostgreSQL schema {schema} 迁移版本为 {actual or '未初始化'}，"
                    f"本镜像要求 {expected}。请先执行对应版本的数据库迁移。"
                )
            _check_langgraph(conn)
    finally:
        engine.dispose()


def check_postgres_version() -> None:
    """检测生产数据库迁移版本，供应用启动探针使用。"""
    _run(upgrade=False)


def migrate_postgres() -> None:
    """执行数据库初始化和版本迁移，供一次性发布任务使用。"""
    database_url = _postgres_database_url()
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(initialize_postgres(
            database_url,
            settings.DATABASE_SCHEMA,
            enable_vector_store=settings.VECTOR_STORE_BACKEND == "pgsql",
        ))
    _run(upgrade=True)


if __name__ == "__main__":
    migrate_postgres()
    print("PostgreSQL 迁移已完成。")
