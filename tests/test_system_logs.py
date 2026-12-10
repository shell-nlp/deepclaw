"""系统日志接口的脱敏、流式和授权回归测试。"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from deepclaw.web_backend.system_logs.capture import (
    ApiLogMiddleware,
    business_module_for_logger,
    business_module_for_path,
    current_exception_details,
    exception_details,
)
from deepclaw.web_backend.system_logs.file_store import FileSystemLogStore
from deepclaw.web_backend.system_logs.router import router
from deepclaw.web_backend.system_logs.service import SystemLogService
from deepclaw.web_backend.system_logs.store import LogSearch


def test_logs_persist_safe_json_and_only_stream_metadata(tmp_path):
    """核对正常接口的入参结果、SSE 摘要、查询保护与写入后的链路。

    Args:
        tmp_path: 测试使用的临时日志目录。
    """
    async def _run() -> None:
        adapter = FileSystemLogStore(tmp_path)
        await adapter.initialize()
        store = SystemLogService(adapter)
        app = FastAPI()
        app.state.system_log_store = store
        app.add_middleware(ApiLogMiddleware)
        app.include_router(router)

        @app.post("/api/example")
        async def example(payload: dict):
            """返回包含敏感字段的测试结果。"""
            return {"status": "success", "access_token": payload["password"]}

        @app.get("/api/events")
        async def events():
            """返回两段 SSE 数据。"""
            return StreamingResponse(
                iter([b"data: part-1\n\n", b"data: part-2\n\n"]),
                media_type="text/event-stream",
            )

        client = TestClient(app)
        response = client.post(
            "/api/example?limit=10&email=private",
            json={"password": "hidden", "enabled": True},
        )
        stream = client.get("/api/events")
        assert stream.text == "data: part-1\n\ndata: part-2\n\n"
        assert client.get("/api/system/logs").status_code == 403
        await store.write_batch()

        reopened = FileSystemLogStore(tmp_path)
        now = datetime.now(UTC)
        matches = await reopened.search(LogSearch(
            since=now - timedelta(hours=1), source="api", category="access", limit=10,
        ))
        access = [record for record in matches.records if record.level == "INFO"]
        assert len(access) >= 2
        # /api/example 这条的字段要脱敏。
        example_match = next(
            (record for record in access if "POST /api/example" in record.message), None
        )
        assert example_match is not None
        d = example_match.details
        assert d["request"]["json"]["password"] == "[已省略]"
        assert d["request"]["json"]["enabled"] is True
        assert d["response"]["json"]["access_token"] == "[已省略]"
        assert d["query"] == {"limit": ["10"], "email": "[已省略]"}
        # /api/events 这条 SSE 不捕获 body，仅保留元数据。
        events_match = next(
            (record for record in access if "GET /api/events" in record.message), None
        )
        assert events_match is not None
        ed = events_match.details
        assert ed["response"]["content_type"] == "text/event-stream"
        assert ed["response"]["complete"] is True

    asyncio.run(_run())


def test_exception_details_include_sanitized_traceback():
    """校验异常详情保留调用位置和完整多行 traceback。"""
    try:
        raise ValueError("password=hidden-value")
    except ValueError as exc:
        details = exception_details(exc)
        current_details = current_exception_details()

    assert details["type"] == "ValueError"
    assert details["stack"][-1]["function"] == "test_exception_details_include_sanitized_traceback"
    assert "Traceback (most recent call last):" in details["traceback"]
    assert "\n  File " in details["traceback"]
    assert "password=hidden-value" not in details["traceback"]
    assert current_details is not None
    assert current_details["traceback"].startswith("Traceback (most recent call last):")


def test_business_module_classification():
    """校验问答、文件、自动化和 MCP 日志的模块归类。"""
    assert business_module_for_path("/api/agui/runs") == "chat"
    assert business_module_for_path("/api/files") == "files"
    assert business_module_for_path("/api/schedules/notifications") == "schedules"
    assert business_module_for_path("/api/mcp/config") == "mcp"
    assert business_module_for_logger("deepclaw.web_backend.agui.router") == "chat"
    assert business_module_for_logger("deepclaw.middleware.cron.executor") == "schedules"
    assert business_module_for_logger("deepclaw.middleware.mcp") == "mcp"
    assert business_module_for_logger("deepclaw.web_backend.files.router") == "files"
