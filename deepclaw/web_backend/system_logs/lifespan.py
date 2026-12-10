"""独立装配日志写入和应用日志订阅。"""

import asyncio
from contextlib import asynccontextmanager

from loguru import logger

from deepclaw.web_backend.system_logs.capture import (
    MASKED,
    SECRET_TEXT,
    TRACE_ID,
    business_module_for_logger,
    current_exception_details,
    exception_details,
)
from deepclaw.web_backend.system_logs.service import create_system_log_service
from deepclaw.web_backend.system_logs.store import BUSINESS_MODULES, LogCategory, SystemLog

AGENT_MODULES = (
    "deepclaw.agents", "deepclaw.middleware", "deepclaw.web_backend.agent",
    "deepclaw.web_backend.agui", "deepclaw.web_backend.mcp_router", "mcp2tool",
)
PRIVATE_MESSAGE_MODULES = (
    "deepclaw.middleware.rag", "deepclaw.middleware.nl2sql", "deepclaw.middleware.analysis_evidence",
)


@asynccontextmanager
async def system_log_lifespan(app):
    """管理文件日志队列，初始化失败时保留容器日志。

    Args:
        app: 当前 FastAPI 应用。
    """
    try:
        store = create_system_log_service()
        await store.store.initialize()
    except Exception as exc:
        logger.warning("系统日志存储初始化失败，异常类型 {}", type(exc).__name__)
        yield
        return

    loop = asyncio.get_running_loop()

    def capture_log(message):
        """归类应用运行记录并传入事件循环。

        Args:
            message: Loguru 日志记录。
        """
        record = message.record
        module = record["name"] or ""
        business_module = business_module_for_logger(module)
        requested_module = record["extra"].get("business_module")
        if requested_module in BUSINESS_MODULES:
            business_module = requested_module
        exception = (
            exception_details(record["exception"])
            if record["exception"]
            else current_exception_details()
        )
        category: LogCategory = "agent" if module.startswith(AGENT_MODULES) else "app"
        if record["level"].no >= 40 or exception:
            category = "error"
        details = {"module": module, "function": record["function"], "line": record["line"]}
        if exception:
            details["exception"] = exception
        summary = record["message"].split("\n", 1)[0]
        if module.startswith(PRIVATE_MESSAGE_MODULES):
            summary = f'{record["function"]} 运行记录'
        entry = SystemLog(
            created_at=record["time"], trace_id=TRACE_ID.get(), level=record["level"].name,
            source="backend", category=category, business_module=business_module,
            message=SECRET_TEXT.sub(MASKED, summary)[:1200],
            details=details,
        )
        if not loop.is_closed():
            loop.call_soon_threadsafe(store.submit, entry)

    app.state.system_log_store = store
    sink = logger.add(capture_log, level="INFO", filter=lambda record: (record["name"] or "").startswith(("deepclaw", "mcp2tool")),
                      backtrace=False, diagnose=False)
    task = asyncio.create_task(store.run())
    try:
        yield
    finally:
        logger.remove(sink)
        await asyncio.sleep(0)
        store.stop.set()
        try:
            async with asyncio.timeout(5):
                await task
        except TimeoutError:
            logger.warning("系统日志关闭时未能在限时内完成写入。")
        finally:
            app.state.system_log_store = None
