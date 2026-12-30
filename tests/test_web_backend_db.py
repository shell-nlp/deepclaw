from types import SimpleNamespace

import pytest


def test_resolve_database_url_prefers_configured_database_url(monkeypatch):
    import deepclaw.web_backend.db as db_module

    monkeypatch.setattr(
        db_module,
        "settings",
        SimpleNamespace(
            DATABASE_URL="postgresql://admin:admin@localhost:55432/deepclaw"
        ),
    )

    resolved = db_module.resolve_database_url()

    assert resolved == "postgresql://admin:admin@localhost:55432/deepclaw"


def test_create_async_engine_checks_postgres_connections_before_reuse(monkeypatch):
    """验证 PostgreSQL 引擎会在复用连接前检查有效性。"""
    import deepclaw.utils.db as db_utils

    captured = {}

    def fake_create_async_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(db_utils, "create_async_engine", fake_create_async_engine)

    db_utils.create_async_engine_from_url("postgresql://example/deepclaw")

    assert captured["url"] == "postgresql+asyncpg://example/deepclaw"
    assert captured["kwargs"]["pool_pre_ping"] is True
    assert captured["kwargs"]["pool_recycle"] == 1800


def test_resolve_database_url_falls_back_to_home_sqlite(monkeypatch, tmp_path):
    import deepclaw.web_backend.db as db_module

    monkeypatch.setattr(db_module, "settings", SimpleNamespace(DATABASE_URL=None))
    monkeypatch.setattr(db_module, "HOME_PATH", tmp_path)

    resolved = db_module.resolve_database_url()

    assert resolved == f"sqlite:///{(tmp_path / 'deepclaw.db').as_posix()}"

def test_resolve_database_url_uses_configured_sqlite_url(monkeypatch, tmp_path):
    """验证 SQLite URL 作为统一数据库连接直接生效。

    Args:
        monkeypatch: pytest 环境与属性补丁工具。
        tmp_path: 隔离测试数据库的临时目录。
    """
    import deepclaw.web_backend.db as db_module

    sqlite_url = f"sqlite:///{(tmp_path / 'nested' / 'deepclaw.db').as_posix()}"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(DATABASE_URL=sqlite_url))

    assert db_module.resolve_database_url() == sqlite_url
    assert (tmp_path / "nested").is_dir()


def test_resolve_database_url_rejects_unsupported_backend(monkeypatch):
    """验证暂不支持的数据库协议会在解析阶段快速失败。

    Args:
        monkeypatch: pytest 环境与属性补丁工具。
    """
    import deepclaw.web_backend.db as db_module

    monkeypatch.setattr(
        db_module,
        "settings",
        SimpleNamespace(DATABASE_URL="mysql://user:password@localhost/deepclaw"),
    )

    with pytest.raises(ValueError, match="仅支持 PostgreSQL 和 SQLite"):
        db_module.resolve_database_url()