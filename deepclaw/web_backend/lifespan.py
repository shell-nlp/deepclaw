import asyncio
import os
from time import perf_counter
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from loguru import logger
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from deepclaw.agent_registry import AgentRegistry
from deepclaw.constant import HOME_PATH
from deepclaw.middleware.cron.agent_runner import AppScheduleAgentRunner
from deepclaw.middleware.cron.executor import schedule_worker
from deepclaw.middleware.cron.schedule_store import get_schedule_store
from deepclaw.middleware.files.service import close_file_service, file_retention_worker
from deepclaw.settings import settings
from deepclaw.utils import prewarm_token_counter
from deepclaw.web_backend.agent_config_store import get_agent_config_store
from deepclaw.web_backend.mcp_store import get_mcp_config_store
from deepclaw.web_backend.model_store import get_model_catalog_store
from deepclaw.web_backend.agui.runtime import AgentRuntimeCache
from deepclaw.web_backend.agent.run_store import (
    get_run_store,
    restore_threads_from_checkpoints,
)
from deepclaw.web_backend.auth.rbac import (
    REVISION_POLL_SECONDS,
    bootstrap_rbac_policy,
    get_enforcer,
    refresh_enforcer_if_stale,
)
from deepclaw.web_backend.auth.service import get_auth_service
from deepclaw.web_backend.channels.lifespan import channel_lifespan
from deepclaw.web_backend.db import require_sqlite_database_path, resolve_database_url
from deepclaw.web_backend.common.agui_runs import (
    get_agui_agents_path,
    get_agui_runs_path,
)
from deepclaw.web_backend.knowledge_bases.service import get_knowledge_base_manager
from deepclaw.utils.db import (
    SQLITE_BUSY_TIMEOUT_SECONDS,
    configure_async_sqlite_connection,
    database_backend,
    postgres_conninfo,
    retry_on_sqlite_lock,
)
from deepclaw.web_backend.pg_pool_diagnostics import register_postgres_pool, unregister_postgres_pool
from deepclaw.web_backend.postgres_bootstrap import initialize_postgres
from deepclaw.web_backend.postgres_migrate import check_postgres_version, repair_dev_checkpoints
from deepclaw.web_backend.sqlite_migration import migrate_sqlite_metadata
from deepclaw.web_backend.system_logs.lifespan import system_log_lifespan


def validate_runtime_settings() -> None:
    """在启动阶段校验关键配置组合，缺依赖时快速失败。

    Raises:
        RuntimeError: 配置组合缺少必需依赖时抛出。
    """
    problems: list[str] = []

    database_type: str | None = None
    try:
        database_url = resolve_database_url()
        database_type = database_backend(database_url)
    except (RuntimeError, ValueError) as exc:
        problems.append(str(exc))

    if database_type is not None and database_type != "postgresql":
        if settings.DATABASE_SCHEMA:
            problems.append("DATABASE_SCHEMA 当前仅支持 PostgreSQL。")
        if settings.DATABASE_MANAGED_MIGRATIONS:
            problems.append("DATABASE_MANAGED_MIGRATIONS 当前仅支持 PostgreSQL。")
    if settings.VECTOR_STORE_BACKEND == "pgsql" and database_type != "postgresql":
        problems.append(
            "VECTOR_STORE_BACKEND=pgsql 时必须配置 PostgreSQL 类型的 DATABASE_URL；"
            "不启用知识库时请设置 VECTOR_STORE_BACKEND=none。"
        )
    # 默认的 sqlite 后端不需要任何外部连接，仅依赖本地文件，无需额外校验。
    if settings.VECTOR_STORE_BACKEND == "elasticsearch" and not settings.ES_URL:
        problems.append(
            "VECTOR_STORE_BACKEND=elasticsearch 时必须配置 ES_URL；"
            "不启用知识库时请设置 VECTOR_STORE_BACKEND=none。"
        )
    if settings.OBJECT_STORAGE_PROVIDER == "minio":
        missing_minio = [
            name
            for name, value in (
                ("MINIO_ENDPOINT_URL", settings.MINIO_ENDPOINT_URL),
                ("MINIO_ACCESS_KEY", settings.MINIO_ACCESS_KEY),
                ("MINIO_SECRET_KEY", settings.MINIO_SECRET_KEY),
            )
            if not value
        ]
        if missing_minio:
            problems.append(
                "OBJECT_STORAGE_PROVIDER=minio 时必须配置 "
                + "、".join(missing_minio)
                + "。"
            )
    if settings.OBJECT_STORAGE_PROVIDER == "rustfs":
        missing_rustfs = [
            name
            for name, value in (
                ("RUSTFS_ENDPOINT_URL", settings.RUSTFS_ENDPOINT_URL),
                ("RUSTFS_ACCESS_KEY", settings.RUSTFS_ACCESS_KEY),
                ("RUSTFS_SECRET_KEY", settings.RUSTFS_SECRET_KEY),
            )
            if not value
        ]
        if missing_rustfs:
            problems.append(
                "OBJECT_STORAGE_PROVIDER=rustfs 时必须配置 "
                + "、".join(missing_rustfs)
                + "。"
            )

    # RBAC 策略必须在服务可用前加载成功，策略损坏时直接失败而不是静默放行或拒绝。
    try:
        if settings.RBAC_STORE_ENABLED:
            bootstrap_rbac_policy()
        get_enforcer()
    except (RuntimeError, ValueError) as exc:
        problems.append(str(exc))

    # SSO 启用时 state 签名密钥与种子配置必须在启动阶段校验通过。
    from deepclaw.web_backend.auth.sso.store import validate_sso_settings

    problems.extend(validate_sso_settings())

    if problems:
        raise RuntimeError("运行时配置校验失败：\n- " + "\n- ".join(problems))


def setup_observability() -> None:
    """按环境变量初始化 Phoenix 可观测性。"""
    try:
        if os.getenv("PHOENIX_COLLECTOR_ENDPOINT"):
            from phoenix.otel import register  # pyright: ignore[reportMissingImports]

            register(
                project_name="default",
                auto_instrument=True,
            )
    except ImportError:
        logger.warning("Phoenix 未安装，跳过可观测性初始化。")


def _lock_retrying_sqlite_adapters():
    """构造遇到 SQLite 锁冲突时自动重试的检查点与长期记忆适配器。

    Returns:
        (检查点类, 长期记忆类)；仅在 SQLite 模式下按需导入 LangGraph 实现。
    """
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from langgraph.store.sqlite.aio import AsyncSqliteStore

    class LockRetryingSqliteSaver(AsyncSqliteSaver):
        """检查点写入遇到短暂锁冲突时重试，避免整轮运行直接失败。"""

        async def aput(self, *args, **kwargs):
            return await retry_on_sqlite_lock(
                lambda: super(LockRetryingSqliteSaver, self).aput(*args, **kwargs)
            )

        async def aput_writes(self, *args, **kwargs):
            return await retry_on_sqlite_lock(
                lambda: super(LockRetryingSqliteSaver, self).aput_writes(*args, **kwargs)
            )

    class LockRetryingSqliteStore(AsyncSqliteStore):
        """长期记忆批量写入遇到短暂锁冲突时重试。"""

        async def abatch(self, ops):
            return await retry_on_sqlite_lock(
                lambda: super(LockRetryingSqliteStore, self).abatch(ops)
            )

    return LockRetryingSqliteSaver, LockRetryingSqliteStore


async def init_agent_env(app: FastAPI) -> None:
    """初始化 LangGraph 检查点与长期记忆存储。

    Args:
        app: 当前 FastAPI 应用。
    """
    checkpointer = None
    store = None
    database_url = resolve_database_url()
    database_type = database_backend(database_url)
    if database_type == "postgresql":
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        database_conninfo = postgres_conninfo(database_url)
        if not settings.DATABASE_MANAGED_MIGRATIONS:
            await asyncio.to_thread(repair_dev_checkpoints, database_conninfo)
        checkpointer_pool = AsyncConnectionPool(
            database_conninfo,
            min_size=settings.DATABASE_AGENT_POOL_MIN_SIZE,
            max_size=settings.DATABASE_CHECKPOINTER_POOL_MAX_SIZE,
            timeout=settings.DATABASE_AGENT_POOL_TIMEOUT_SECONDS,
            name="deepclaw-checkpointer",
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
                "application_name": "deepclaw-checkpointer",
            },
            check=AsyncConnectionPool.check_connection,
            open=False,
        )
        await checkpointer_pool.open(wait=True)
        register_postgres_pool("checkpointer", checkpointer_pool)
        checkpointer = AsyncPostgresSaver(checkpointer_pool)
        if not settings.DATABASE_MANAGED_MIGRATIONS:
            await checkpointer.setup()

        app.state.agent_checkpointer_pool = checkpointer_pool
        app.state.agent_sqlite_exit_stack = None
        app.state.checkpointer = checkpointer
        logger.info("使用带连接池的 AsyncPostgresSaver 作为检查点")
        # ------------------------------------------------------
        from langgraph.store.postgres.aio import AsyncPostgresStore

        store_ctx = AsyncPostgresStore.from_conn_string(
            database_conninfo,
            pool_config={
                "min_size": settings.DATABASE_AGENT_POOL_MIN_SIZE,
                "max_size": settings.DATABASE_STORE_POOL_MAX_SIZE,
                "timeout": settings.DATABASE_AGENT_POOL_TIMEOUT_SECONDS,
                "name": "deepclaw-langgraph-store",
                "check": AsyncConnectionPool.check_connection,
                "kwargs": {"application_name": "deepclaw-langgraph-store"},
            },
        )
        store = await store_ctx.__aenter__()
        if isinstance(getattr(store, "conn", None), AsyncConnectionPool):
            register_postgres_pool("langgraph_store", store.conn)
        if not settings.DATABASE_MANAGED_MIGRATIONS:
            await store.setup()
        app.state.langgraph_store_ctx = store_ctx
        app.state.store = store
        logger.info(
            "LangGraph PostgreSQL 连接池就绪 checkpointer={}/{} store={}/{} timeout={}s",
            settings.DATABASE_AGENT_POOL_MIN_SIZE,
            settings.DATABASE_CHECKPOINTER_POOL_MAX_SIZE,
            settings.DATABASE_AGENT_POOL_MIN_SIZE,
            settings.DATABASE_STORE_POOL_MAX_SIZE,
            settings.DATABASE_AGENT_POOL_TIMEOUT_SECONDS,
        )
    elif database_type == "sqlite":
        import aiosqlite

        sqlite_saver_cls, sqlite_store_cls = _lock_retrying_sqlite_adapters()

        state_db_path = require_sqlite_database_path(database_url)
        sqlite_exit_stack = AsyncExitStack()
        try:
            checkpointer_conn = await sqlite_exit_stack.enter_async_context(
                aiosqlite.connect(
                    str(state_db_path), timeout=SQLITE_BUSY_TIMEOUT_SECONDS
                )
            )
            await configure_async_sqlite_connection(checkpointer_conn)
            checkpointer = sqlite_saver_cls(checkpointer_conn)
            await checkpointer.setup()
            # 必须用 isolation_level=None：AsyncSqliteStore 假设连接处于自动提交模式，
            # 否则其 setup/读写会留下未提交事务，持续占用写锁并阻塞检查点写入。
            store_conn = await sqlite_exit_stack.enter_async_context(
                aiosqlite.connect(
                    str(state_db_path),
                    timeout=SQLITE_BUSY_TIMEOUT_SECONDS,
                    isolation_level=None,
                )
            )
            await configure_async_sqlite_connection(store_conn)
            store = sqlite_store_cls(store_conn)
            await store.setup()
        except BaseException:
            await sqlite_exit_stack.aclose()
            raise
        app.state.agent_checkpointer_pool = None
        app.state.agent_sqlite_exit_stack = sqlite_exit_stack
        app.state.langgraph_store_ctx = None
        logger.info(
            "使用 AsyncSqliteSaver 与 AsyncSqliteStore 持久化统一数据库 path={}",
            state_db_path,
        )
    else:
        raise RuntimeError(f"当前版本不支持 DATABASE_URL 的数据库类型: {database_type}")

    app.state.checkpointer = checkpointer
    app.state.store = store


async def close_agent_env(app: FastAPI) -> None:
    """释放 LangGraph 检查点与长期记忆资源。

    Args:
        app: 当前 FastAPI 应用。
    """
    checkpointer_pool = getattr(app.state, "agent_checkpointer_pool", None)
    if checkpointer_pool is not None:
        unregister_postgres_pool("checkpointer")
        await checkpointer_pool.close()
        app.state.agent_checkpointer_pool = None

    store_ctx = getattr(app.state, "langgraph_store_ctx", None)
    if store_ctx is not None:
        unregister_postgres_pool("langgraph_store")
        await store_ctx.__aexit__(None, None, None)
        app.state.langgraph_store_ctx = None

    sqlite_exit_stack = getattr(app.state, "agent_sqlite_exit_stack", None)
    if sqlite_exit_stack is not None:
        await sqlite_exit_stack.aclose()
        app.state.agent_sqlite_exit_stack = None


async def watch_model_catalog(runtime_cache: AgentRuntimeCache) -> None:
    """同步其他进程修改的模型目录并刷新智能体缓存。

    Args:
        runtime_cache: 当前进程的智能体运行时缓存。
    """
    while True:
        await asyncio.sleep(REVISION_POLL_SECONDS)
        try:
            if await get_model_catalog_store().refresh():
                await runtime_cache.close()
        except Exception as exc:
            logger.warning("模型目录同步失败: {}", type(exc).__name__)


async def watch_rbac_revision() -> None:
    """周期比对策略版本号，让其他进程及时跟进策略变更。

    Args:
        无。
    """
    while True:
        await asyncio.sleep(REVISION_POLL_SECONDS)
        try:
            await refresh_enforcer_if_stale()
        except Exception as exc:  # noqa: BLE001 - 轮询失败不应中断服务
            logger.warning("策略版本轮询失败: {}", exc)


def _bootstrap_postgres(database_url: str, schema_name: str | None, enable_vector_store: bool) -> None:
    """在独立事件循环中初始化数据库，避免 Windows 默认循环无法驱动异步 psycopg。

    Args:
        database_url: 带有目标库名的 PostgreSQL 连接串。
        schema_name: 可选的应用 schema。
        enable_vector_store: 是否初始化向量检索扩展。
    """
    import sys

    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(initialize_postgres(
            database_url,
            schema_name,
            enable_vector_store=enable_vector_store,
        ))


@asynccontextmanager
async def app_lifespan(app: FastAPI):
    """在业务启动前启用日志，并记录启动或关闭异常。

    Args:
        app: 当前 FastAPI 应用。
    """
    async with system_log_lifespan(app):
        try:
            async with _business_lifespan(app):
                yield
        except Exception:
            logger.exception("后端生命周期异常")
            raise


@asynccontextmanager
async def _business_lifespan(app: FastAPI):
    """管理应用启动初始化与关闭清理。

    Args:
        app: 当前 FastAPI 应用。
    """
    database_url = resolve_database_url()
    database_type = database_backend(database_url)
    if settings.DATABASE_MANAGED_MIGRATIONS:
        if database_type != "postgresql":
            raise RuntimeError("DATABASE_MANAGED_MIGRATIONS 当前仅支持 PostgreSQL。")
        await asyncio.to_thread(check_postgres_version)
    elif database_type == "postgresql":
        await asyncio.to_thread(
            _bootstrap_postgres,
            database_url,
            settings.DATABASE_SCHEMA,
            settings.VECTOR_STORE_BACKEND == "pgsql",
        )
    if database_type == "sqlite":
        await asyncio.to_thread(migrate_sqlite_metadata, Path(HOME_PATH))
    model_store = get_model_catalog_store()
    await model_store.initialize()
    tokenizer_started = perf_counter()
    try:
        await asyncio.to_thread(prewarm_token_counter, model_name=settings.CHAT_MODEL_NAME)
        logger.info("Tokenizer 预热完成 duration_ms={:.2f}", (perf_counter() - tokenizer_started) * 1000)
    except Exception as exc:
        logger.warning(
            "Tokenizer 预热失败，首次对话可能变慢 duration_ms={:.2f} error_type={} error={}",
            (perf_counter() - tokenizer_started) * 1000,
            type(exc).__name__,
            str(exc),
        )
    mcp_store = get_mcp_config_store()
    await mcp_store.initialize()
    validate_runtime_settings()
    setup_observability()
    await init_agent_env(app)
    app.state.agent_registry = AgentRegistry.discover()
    run_store = get_run_store()
    await run_store.initialize()
    default_agent = app.state.agent_registry.resolve(None)
    await restore_threads_from_checkpoints(
        run_store,
        app.state.checkpointer,
        default_agent_id=default_agent.agent_id,
    )
    runtime_cache = getattr(app.state, "agent_runtime_cache", None)
    if runtime_cache is None:
        runtime_cache = AgentRuntimeCache()
        app.state.agent_runtime_cache = runtime_cache
    backend_type, _ = await get_agent_config_store().load_runtime()
    await runtime_cache.preload(
        app=app,
        agents=app.state.agent_registry.list_agents(),
        checkpointer=app.state.checkpointer,
        store=app.state.store,
        run_store=run_store,
        backend_type=backend_type,
    )
    logger.info(
        "AG-UI runs={} | agents={}",
        get_agui_runs_path(),
        get_agui_agents_path(),
    )
    from deepclaw.web_backend.background_tasks.runtime import (
        get_background_task_runtime,
    )

    background_task_runtime = get_background_task_runtime()
    app.state.background_task_runtime = background_task_runtime
    await background_task_runtime.startup()
    await get_auth_service().bootstrap_admin_if_needed()
    # 未启用向量库时跳过知识库初始化，保证无中间件也能启动
    upload_manager = None
    if settings.VECTOR_STORE_BACKEND != "none":
        upload_manager = get_knowledge_base_manager()
        await upload_manager.start_upload_workers()
    rbac_watch = asyncio.create_task(watch_rbac_revision()) if settings.RBAC_STORE_ENABLED else None
    schedule_store = get_schedule_store()
    schedule_agent_runner = AppScheduleAgentRunner(app)
    app.state.schedule_agent_runner = schedule_agent_runner
    app.state.manual_schedule_tasks = set()
    schedule_task = asyncio.create_task(schedule_worker(schedule_store, schedule_agent_runner))
    file_retention_task = asyncio.create_task(file_retention_worker())
    model_watch = asyncio.create_task(watch_model_catalog(runtime_cache))
    try:
        async with channel_lifespan():
            yield
    finally:
        model_watch.cancel()
        with suppress(asyncio.CancelledError):
            await model_watch
        schedule_task.cancel()
        with suppress(asyncio.CancelledError):
            await schedule_task
        manual_tasks = list(app.state.manual_schedule_tasks)
        for task in manual_tasks:
            task.cancel()
        if manual_tasks:
            await asyncio.gather(*manual_tasks, return_exceptions=True)
        app.state.manual_schedule_tasks.clear()
        app.state.schedule_agent_runner = None
        await model_store.engine.dispose()
        get_model_catalog_store.cache_clear()
        await mcp_store.engine.dispose()
        get_mcp_config_store.cache_clear()
        from deepclaw.web_backend.skills.service import skill_manager
        await skill_manager.close()
        await schedule_store.engine.dispose()
        get_schedule_store.cache_clear()
        if rbac_watch is not None:
            rbac_watch.cancel()
            with suppress(asyncio.CancelledError):
                await rbac_watch
        if upload_manager is not None:
            await upload_manager.stop_upload_workers()
        runtime_cache = getattr(app.state, "agent_runtime_cache", None)
        if runtime_cache is not None:
            await runtime_cache.close()
        background_task_runtime = getattr(app.state, "background_task_runtime", None)
        if background_task_runtime is not None:
            await background_task_runtime.shutdown()
            app.state.background_task_runtime = None
        from deepclaw.web_backend.background_tasks.runtime import (
            get_background_task_runtime,
        )
        from deepclaw.web_backend.background_tasks.store import (
            get_background_task_store,
        )

        await get_background_task_store().close()
        get_background_task_store.cache_clear()
        get_background_task_runtime.cache_clear()
        await get_run_store().close()
        from deepclaw.web_backend.devices.store import close_device_store
        await close_device_store()
        file_retention_task.cancel()
        with suppress(asyncio.CancelledError):
            await file_retention_task
        await close_file_service()
        await close_agent_env(app)
