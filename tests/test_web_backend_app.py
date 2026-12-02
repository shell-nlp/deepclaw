import importlib
import asyncio
import sys
import types
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient


def _load_app_module(monkeypatch):
    router_modules = [
        "deepclaw.web_backend.agui.router",
        "deepclaw.web_backend.auth.router",
        "deepclaw.web_backend.channels.router",
        "deepclaw.web_backend.knowledge_bases.router",
        "deepclaw.web_backend.skills.router",
    ]
    for module_name in router_modules:
        module = types.ModuleType(module_name)
        module.router = APIRouter()
        monkeypatch.setitem(sys.modules, module_name, module)

    from deepclaw.web_backend import app as app_module
    from deepclaw.web_backend import lifespan as lifespan_module

    app_module = importlib.reload(app_module)
    lifespan_module = importlib.reload(lifespan_module)

    async def noop_preload(self, **kwargs):
        """跳过启动阶段智能体预热。

        Args:
            self: 运行时缓存实例。
            **kwargs: 预热参数。
        """
        return None

    monkeypatch.setattr(lifespan_module.AgentRuntimeCache, "preload", noop_preload)
    from deepclaw.web_backend.agent.run_store import InMemoryRunStore
    run_store = InMemoryRunStore()
    monkeypatch.setattr(lifespan_module, "get_run_store", lambda: run_store)
    class UploadManagerSpy:
        """隔离应用生命周期里的知识库 worker。"""

        async def start_upload_workers(self):
            """模拟启动上传 worker。

            Args:
                无。
            """

        async def stop_upload_workers(self):
            """模拟停止上传 worker。

            Args:
                无。
            """

    monkeypatch.setattr(lifespan_module, "get_knowledge_base_manager", UploadManagerSpy)

    async def noop_initialize_postgres(*args, **kwargs):
        """测试不连接真实 PostgreSQL。

        Args:
            *args: 连接参数。
            **kwargs: 扩展参数。
        """
        return None

    monkeypatch.setattr(lifespan_module, "initialize_postgres", noop_initialize_postgres)
    return app_module, lifespan_module


def test_importing_app_module_does_not_create_app(monkeypatch):
    import langgraph.checkpoint.memory as checkpoint_memory

    def fail_on_import(*args, **kwargs):
        raise AssertionError("模块导入阶段不应初始化 InMemorySaver")

    monkeypatch.setattr(checkpoint_memory, "InMemorySaver", fail_on_import)

    _load_app_module(monkeypatch)


def test_app_module_does_not_export_app_instance(monkeypatch):
    app_module, _ = _load_app_module(monkeypatch)

    with pytest.raises(AttributeError):
        getattr(app_module, "app")


def test_create_app_defers_agent_env_init_to_lifespan(monkeypatch):
    from contextlib import asynccontextmanager

    app_module, lifespan_module = _load_app_module(monkeypatch)

    checkpointer = object()
    store = object()
    init_calls = 0

    async def fake_init_agent_env(app):
        nonlocal init_calls
        init_calls += 1
        app.state.checkpointer = checkpointer
        app.state.store = store
        app.state.langgraph_store_ctx = None

    class ServiceSpy:
        async def bootstrap_admin_if_needed(self):
            return None

    @asynccontextmanager
    async def noop_channel_lifespan():
        yield

    monkeypatch.setattr(lifespan_module, "init_agent_env", fake_init_agent_env)
    monkeypatch.setattr(lifespan_module, "setup_observability", lambda: None)
    monkeypatch.setattr(lifespan_module, "channel_lifespan", noop_channel_lifespan)
    monkeypatch.setattr(lifespan_module, "get_auth_service", lambda: ServiceSpy())

    app = app_module.create_app()

    assert init_calls == 0

    with TestClient(app):
        pass

    assert init_calls == 1
    assert app.state.checkpointer is checkpointer
    assert app.state.store is store


def test_init_agent_env_uses_checked_postgres_connection_pools(monkeypatch):
    """验证代理环境为检查点和长期记忆配置失效连接检查。"""
    _, lifespan_module = _load_app_module(monkeypatch)

    class FakeCheckpointer:
        def __init__(self, pool):
            """记录传入检查点的连接池。

            Args:
                pool: 模拟的 PostgreSQL 连接池。
            """
            self.pool = pool
            self.setup_calls = 0

        async def setup(self):
            """记录检查点初始化调用。"""
            self.setup_calls += 1

    class FakeCheckpointerPool:
        check_connection = object()

        def __init__(self, *args, **kwargs):
            """记录连接池构造参数。

            Args:
                *args: 位置参数。
                **kwargs: 关键字参数。
            """
            self.args = args
            self.kwargs = kwargs
            self.open_calls = []

        async def open(self, *, wait=False):
            """记录连接池打开调用。

            Args:
                wait: 是否等待初始连接建立完成。
            """
            self.open_calls.append(wait)

    class FakeStore:
        def __init__(self):
            self.setup_calls = 0

        async def setup(self):
            self.setup_calls += 1

    class FakeStoreCtx:
        def __init__(self, store):
            self.store = store

        def __enter__(self):
            return self.store

        def __exit__(self, exc_type, exc, tb):
            return None

        async def __aenter__(self):
            return self.store

        async def __aexit__(self, exc_type, exc, tb):
            return None

    store = FakeStore()
    store_ctx = FakeStoreCtx(store)

    checkpoint_module = types.ModuleType("langgraph.checkpoint.postgres.aio")
    checkpoint_module.AsyncPostgresSaver = FakeCheckpointer
    store_module = types.ModuleType("langgraph.store.postgres.aio")
    store_module.AsyncPostgresStore = types.SimpleNamespace(
        from_conn_string=lambda *args, **kwargs: store_ctx
    )

    monkeypatch.setitem(sys.modules, "langgraph.checkpoint.postgres.aio", checkpoint_module)
    monkeypatch.setitem(sys.modules, "langgraph.store.postgres.aio", store_module)
    monkeypatch.setattr(lifespan_module, "AsyncConnectionPool", FakeCheckpointerPool)
    monkeypatch.setattr(lifespan_module.settings, "PG_DATABASE_URL", "postgresql://example")
    monkeypatch.setattr(lifespan_module.settings, "PG_DATABASE_SCHEMA", "app")
    repaired_databases = []
    monkeypatch.setattr(lifespan_module, "repair_dev_checkpoints", repaired_databases.append)

    app = lifespan_module.FastAPI()

    asyncio.run(lifespan_module.init_agent_env(app))

    checkpointer_pool = app.state.agent_checkpointer_pool
    assert isinstance(checkpointer_pool, FakeCheckpointerPool)
    assert checkpointer_pool.args == ('host=example options=-csearch_path="app"',)
    assert repaired_databases == list(checkpointer_pool.args)
    assert checkpointer_pool.kwargs["check"] is FakeCheckpointerPool.check_connection
    assert checkpointer_pool.kwargs["min_size"] == 2
    assert checkpointer_pool.kwargs["max_size"] == 20
    assert checkpointer_pool.kwargs["timeout"] == 30
    assert checkpointer_pool.kwargs["name"] == "deepclaw-checkpointer"
    assert checkpointer_pool.open_calls == [True]
    assert app.state.checkpointer.pool is checkpointer_pool
    assert app.state.store is store
    assert app.state.langgraph_store_ctx is store_ctx
    assert app.state.checkpointer.setup_calls == 1
    assert store.setup_calls == 1


def test_create_app_agent_route_remains_postable_with_frontend_mount(monkeypatch, tmp_path: Path):
    from contextlib import asynccontextmanager

    app_module, lifespan_module = _load_app_module(monkeypatch)
    frontend_out = tmp_path / "frontend" / "out"
    frontend_out.mkdir(parents=True)
    (frontend_out / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")

    async def fake_init_agent_env(app):
        app.state.checkpointer = object()
        app.state.store = object()
        app.state.langgraph_store_ctx = None

    fake_agui_router = APIRouter()

    @fake_agui_router.post("/api/agui/runs")
    async def create_run():
        return {"ok": True}

    class ServiceSpy:
        async def bootstrap_admin_if_needed(self):
            return None

    @asynccontextmanager
    async def noop_channel_lifespan():
        yield

    monkeypatch.setattr(lifespan_module, "resolve_frontend_path", lambda: frontend_out)
    monkeypatch.setattr(lifespan_module, "init_agent_env", fake_init_agent_env)
    monkeypatch.setattr(app_module, "agui_router", fake_agui_router)
    monkeypatch.setattr(lifespan_module, "setup_observability", lambda: None)
    monkeypatch.setattr(lifespan_module, "channel_lifespan", noop_channel_lifespan)
    monkeypatch.setattr(lifespan_module, "get_auth_service", lambda: ServiceSpy())

    with TestClient(app_module.create_app()) as client:
        response = client.post("/api/agui/runs", json={"query": "你好"})

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_create_app_serves_exported_login_html_route(monkeypatch, tmp_path: Path):
    frontend_out = tmp_path / "frontend" / "out"
    frontend_out.mkdir(parents=True)
    (frontend_out / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")
    (frontend_out / "login.html").write_text("<html><body>login</body></html>", encoding="utf-8")

    from contextlib import asynccontextmanager

    app_module, lifespan_module = _load_app_module(monkeypatch)

    monkeypatch.setattr(lifespan_module, "resolve_frontend_path", lambda: frontend_out)
    async def fake_init_agent_env(app):
        app.state.checkpointer = object()
        app.state.store = object()
        app.state.langgraph_store_ctx = None

    class ServiceSpy:
        async def bootstrap_admin_if_needed(self):
            return None

    @asynccontextmanager
    async def noop_channel_lifespan():
        yield

    monkeypatch.setattr(lifespan_module, "init_agent_env", fake_init_agent_env)
    monkeypatch.setattr(lifespan_module, "setup_observability", lambda: None)
    monkeypatch.setattr(lifespan_module, "channel_lifespan", noop_channel_lifespan)
    monkeypatch.setattr(lifespan_module, "get_auth_service", lambda: ServiceSpy())

    with TestClient(app_module.create_app()) as client:
        response = client.get("/login")

    assert response.status_code == 200
    assert "login" in response.text


def test_validate_runtime_settings_allows_disabled_vector_store(monkeypatch):
    """验证 VECTOR_STORE_BACKEND=none 时无中间件也能通过启动校验。"""

    _, lifespan_module = _load_app_module(monkeypatch)
    monkeypatch.setattr(lifespan_module.settings, "VECTOR_STORE_BACKEND", "none")
    monkeypatch.setattr(lifespan_module.settings, "PG_DATABASE_URL", None)
    monkeypatch.setattr(lifespan_module.settings, "ES_URL", None)

    lifespan_module.validate_runtime_settings()


def test_create_app_starts_without_vector_store(monkeypatch, tmp_path: Path):
    """验证关闭向量库后启动不初始化知识库，静态页面仍可访问。"""

    from contextlib import asynccontextmanager

    app_module, lifespan_module = _load_app_module(monkeypatch)
    frontend_out = tmp_path / "frontend" / "out"
    frontend_out.mkdir(parents=True)
    (frontend_out / "index.html").write_text("<html><body>index</body></html>", encoding="utf-8")

    async def fake_init_agent_env(app):
        app.state.checkpointer = object()
        app.state.store = object()
        app.state.langgraph_store_ctx = None

    class ServiceSpy:
        async def bootstrap_admin_if_needed(self):
            return None

    @asynccontextmanager
    async def noop_channel_lifespan():
        yield

    def fail_manager():
        raise AssertionError("VECTOR_STORE_BACKEND=none 时不应初始化知识库")

    monkeypatch.setattr(lifespan_module.settings, "VECTOR_STORE_BACKEND", "none")
    monkeypatch.setattr(lifespan_module, "resolve_frontend_path", lambda: frontend_out)
    monkeypatch.setattr(lifespan_module, "get_knowledge_base_manager", fail_manager)
    monkeypatch.setattr(lifespan_module, "init_agent_env", fake_init_agent_env)
    monkeypatch.setattr(lifespan_module, "setup_observability", lambda: None)
    monkeypatch.setattr(lifespan_module, "channel_lifespan", noop_channel_lifespan)
    monkeypatch.setattr(lifespan_module, "get_auth_service", lambda: ServiceSpy())

    with TestClient(app_module.create_app()) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "index" in response.text


def test_validate_runtime_settings_rejects_incomplete_rustfs(monkeypatch):
    """验证启用 RustFS 但缺少连接参数时启动快速失败。

    Args:
        monkeypatch: pytest 环境补丁工具。
    """
    _, lifespan_module = _load_app_module(monkeypatch)
    monkeypatch.setattr(lifespan_module.settings, "OBJECT_STORAGE_PROVIDER", "rustfs")
    monkeypatch.setattr(lifespan_module.settings, "RUSTFS_ENDPOINT_URL", None)
    monkeypatch.setattr(lifespan_module.settings, "RUSTFS_ACCESS_KEY", None)
    monkeypatch.setattr(lifespan_module.settings, "RUSTFS_SECRET_KEY", None)

    with pytest.raises(RuntimeError, match="RUSTFS_ENDPOINT_URL"):
        lifespan_module.validate_runtime_settings()


def test_validate_runtime_settings_rejects_pgsql_without_database(monkeypatch):
    """验证选择 pgsql 但缺少 PG_DATABASE_URL 时启动快速失败。"""
    _, lifespan_module = _load_app_module(monkeypatch)
    monkeypatch.setattr(lifespan_module.settings, "VECTOR_STORE_BACKEND", "pgsql")
    monkeypatch.setattr(lifespan_module.settings, "PG_DATABASE_URL", None)

    with pytest.raises(RuntimeError, match="PG_DATABASE_URL"):
        lifespan_module.validate_runtime_settings()
