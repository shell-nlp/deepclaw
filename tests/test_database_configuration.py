import sqlite3

import pytest


def test_database_settings_accepts_legacy_pg_env_aliases(monkeypatch):
    """验证旧 PG_* 环境变量仍可映射到通用 DATABASE_* 配置。

    Args:
        monkeypatch: pytest 环境变量补丁工具。
    """
    from deepclaw.settings import Settings

    canonical_names = (
        "DATABASE_URL",
        "DATABASE_SCHEMA",
        "DATABASE_MANAGED_MIGRATIONS",
        "DATABASE_AGENT_POOL_MIN_SIZE",
        "DATABASE_CHECKPOINTER_POOL_MAX_SIZE",
        "DATABASE_STORE_POOL_MAX_SIZE",
        "DATABASE_AGENT_POOL_TIMEOUT_SECONDS",
    )
    for name in canonical_names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PG_DATABASE_URL", "postgresql://legacy/deepclaw")
    monkeypatch.setenv("PG_DATABASE_SCHEMA", "legacy_app")
    monkeypatch.setenv("PG_DATABASE_MANAGED_MIGRATIONS", "true")
    monkeypatch.setenv("PG_AGENT_POOL_MIN_SIZE", "3")
    monkeypatch.setenv("PG_CHECKPOINTER_POOL_MAX_SIZE", "30")
    monkeypatch.setenv("PG_STORE_POOL_MAX_SIZE", "25")
    monkeypatch.setenv("PG_AGENT_POOL_TIMEOUT_SECONDS", "45")

    configured = Settings(_env_file=None)

    assert configured.DATABASE_URL == "postgresql://legacy/deepclaw"
    assert configured.DATABASE_SCHEMA == "legacy_app"
    assert configured.DATABASE_MANAGED_MIGRATIONS is True
    assert configured.DATABASE_AGENT_POOL_MIN_SIZE == 3
    assert configured.DATABASE_CHECKPOINTER_POOL_MAX_SIZE == 30
    assert configured.DATABASE_STORE_POOL_MAX_SIZE == 25
    assert configured.DATABASE_AGENT_POOL_TIMEOUT_SECONDS == 45


def test_database_settings_prefers_canonical_over_legacy_env(monkeypatch):
    """验证新旧环境变量同时存在时优先使用 DATABASE_URL。

    Args:
        monkeypatch: pytest 环境变量补丁工具。
    """
    from deepclaw.settings import Settings

    monkeypatch.setenv("DATABASE_URL", "sqlite:///canonical.db")
    monkeypatch.setenv("PG_DATABASE_URL", "postgresql://legacy/deepclaw")

    assert Settings(_env_file=None).DATABASE_URL == "sqlite:///canonical.db"


def test_database_backend_helpers_normalize_supported_urls():
    """验证数据库协议识别和异步驱动转换支持通用配置。

    Args:
        无。
    """
    from deepclaw.utils.db import database_backend, make_async_url

    assert database_backend("postgresql+psycopg://user:pass@localhost/deepclaw") == "postgresql"
    assert database_backend("sqlite:///deepclaw.db") == "sqlite"
    assert make_async_url("postgresql://user:pass@localhost/deepclaw") == (
        "postgresql+asyncpg://user:pass@localhost/deepclaw"
    )
    assert make_async_url("sqlite:///deepclaw.db") == "sqlite+aiosqlite:///deepclaw.db"


def test_migrate_sqlite_agent_state_into_unified_database(monkeypatch, tmp_path):
    """验证旧 agent_state.db 合并到统一 SQLite 并替换旧 checkpoints 镜像表。

    Args:
        monkeypatch: pytest 属性补丁工具。
        tmp_path: 隔离测试数据库的临时目录。
    """
    from deepclaw.web_backend import sqlite_migration

    target = tmp_path / "deepclaw.db"
    legacy = tmp_path / "agent_state.db"
    with sqlite3.connect(target) as connection:
        connection.execute(
            "CREATE TABLE checkpoints ("
            "thread_id TEXT, checkpoint_ns TEXT, checkpoint_id TEXT, checkpoint TEXT)"
        )
        connection.execute(
            "CREATE TABLE preserved_metadata (id INTEGER PRIMARY KEY, value TEXT)"
        )
        connection.execute("INSERT INTO preserved_metadata(value) VALUES ('kept')")

    with sqlite3.connect(legacy) as connection:
        connection.execute(
            "CREATE TABLE checkpoints ("
            "thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '', "
            "checkpoint_id TEXT NOT NULL, parent_checkpoint_id TEXT, type TEXT, "
            "checkpoint BLOB, metadata BLOB, PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id))"
        )
        connection.execute(
            "CREATE TABLE writes ("
            "thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '', "
            "checkpoint_id TEXT NOT NULL, task_id TEXT NOT NULL, task_path TEXT NOT NULL DEFAULT '', "
            "idx INTEGER NOT NULL, channel TEXT NOT NULL, type TEXT, value BLOB, "
            "PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx))"
        )
        connection.execute(
            "CREATE TABLE store_migrations (v INTEGER PRIMARY KEY)"
        )
        connection.execute("CREATE TABLE store (prefix TEXT NOT NULL, key TEXT NOT NULL, value BLOB, PRIMARY KEY (prefix, key))")
        connection.execute(
            "INSERT INTO checkpoints "
            "(thread_id, checkpoint_ns, checkpoint_id, checkpoint, metadata) "
            "VALUES ('thread-1', '', 'checkpoint-1', X'01', '{}')"
        )
        connection.execute(
            "INSERT INTO writes "
            "(thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, value) "
            "VALUES ('thread-1', '', 'checkpoint-1', 'task-1', 0, 'messages', X'02')"
        )
        connection.execute("INSERT INTO store_migrations(v) VALUES (0)")
        connection.execute("INSERT INTO store(prefix, key, value) VALUES ('memories', 'k', X'03')")

    monkeypatch.setattr(
        sqlite_migration,
        "resolve_database_url",
        lambda: f"sqlite:///{target.as_posix()}",
    )

    sqlite_migration.migrate_sqlite_metadata(tmp_path)
    with sqlite3.connect(legacy) as connection:
        connection.execute(
            "INSERT INTO checkpoints "
            "(thread_id, checkpoint_ns, checkpoint_id, checkpoint, metadata) "
            "VALUES ('thread-2', '', 'checkpoint-2', X'04', '{}')"
        )
    sqlite_migration.migrate_sqlite_metadata(tmp_path)

    with sqlite3.connect(target) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(checkpoints)")}
        assert {"type", "metadata"}.issubset(columns)
        assert connection.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM writes").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM store").fetchone()[0] == 1
        assert connection.execute("SELECT value FROM preserved_metadata").fetchone()[0] == "kept"
        assert connection.execute(
            "SELECT COUNT(*) FROM metadata_imports WHERE source = 'agent_state.db'"
        ).fetchone()[0] == 1


def test_migrate_sqlite_rejects_nonempty_legacy_checkpoint_mirror(monkeypatch, tmp_path):
    """验证非空旧 checkpoints 镜像表不会被静默删除。

    Args:
        monkeypatch: pytest 属性补丁工具。
        tmp_path: 隔离测试数据库的临时目录。
    """
    from deepclaw.web_backend import sqlite_migration

    target = tmp_path / "deepclaw.db"
    with sqlite3.connect(target) as connection:
        connection.execute(
            "CREATE TABLE checkpoints (thread_id TEXT, checkpoint_ns TEXT, checkpoint_id TEXT, checkpoint TEXT)"
        )
        connection.execute(
            "INSERT INTO checkpoints VALUES ('thread-1', '', 'checkpoint-1', '{}')"
        )
    monkeypatch.setattr(
        sqlite_migration,
        "resolve_database_url",
        lambda: f"sqlite:///{target.as_posix()}",
    )

    with pytest.raises(RuntimeError, match="非空的历史 checkpoints 镜像表"):
        sqlite_migration.migrate_sqlite_metadata(tmp_path)