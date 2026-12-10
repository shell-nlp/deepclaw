"""通过角色权限查询已脱敏的系统日志。"""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from deepclaw.web_backend.auth.rbac.dependencies import require_permission
from deepclaw.web_backend.auth.dependencies import require_authenticated_actor
from deepclaw.web_backend.system_logs.process_logs import (
    ProcessLogPage,
    available_process_log_segments,
    read_process_log_after,
    read_process_log_tail,
)
from deepclaw.web_backend.system_logs.store import LOG_PATH, BusinessModule, LogCategory, LogSearch, SystemLog

router = APIRouter(tags=["system-logs"])


class SystemLogResponse(BaseModel):
    """单条日志及关联信息。"""

    model_config = ConfigDict(from_attributes=True, ser_json_temporal="iso8601")

    id: str
    trace_id: str | None
    created_at: datetime
    level: str
    source: str
    category: LogCategory
    business_module: BusinessModule
    message: str
    details: dict


class SystemLogPageResponse(BaseModel):
    """分页日志及下一页的查询位置。"""

    items: list[SystemLogResponse]
    next_offset: int | None
    scan_limited: bool = False


class SystemLogQueryRequest(BaseModel):
    """可组合的日志检索条件。"""

    hours: int = Field(default=24, ge=1, le=24 * 90)
    since: datetime | None = None
    until: datetime | None = None
    level: Literal["INFO", "WARNING", "ERROR", "CRITICAL"] | None = None
    source: Literal["api", "backend", "frontend"] | None = None
    category: LogCategory | None = None
    business_module: BusinessModule | None = None
    trace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    keyword: str | None = Field(default=None, max_length=120)
    offset: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=40, ge=1, le=100)


class ProcessLogLineResponse(BaseModel):
    """一条原始控制台日志。"""

    offset: int
    text: str


class ProcessLogSegmentResponse(BaseModel):
    """一个可读取的控制台日志轮转段。"""

    segment: str
    label: str
    size: int
    modified_at: datetime


class ProcessLogMetaResponse(BaseModel):
    """原始控制台日志的可用轮转段。"""

    available: bool
    segments: list[ProcessLogSegmentResponse]


class ProcessLogPageResponse(BaseModel):
    """原始控制台日志的有界分页结果。"""

    segment: str
    file_size: int
    modified_at: datetime | None
    lines: list[ProcessLogLineResponse]
    next_before: int | None = None
    next_after: int | None = None
    has_more: bool = False
    reset: bool = False


class BrowserErrorRequest(BaseModel):
    """浏览器只上报错误分类及受限的脚本位置。"""

    kind: Literal["script_error", "unhandled_rejection"]
    script: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}\.js$")
    line: int | None = Field(default=None, ge=0, le=1_000_000)
    column: int | None = Field(default=None, ge=0, le=1_000_000)


@router.post("/api/system/client-errors", status_code=204, dependencies=[Depends(require_authenticated_actor)])
async def report_browser_error(request: Request, payload: BrowserErrorRequest) -> Response:
    """保存已登录浏览器上报的错误位置。

    Args:
        request: 当前上报请求。
        payload: 错误分类和脚本位置。
    """
    store = getattr(request.app.state, "system_log_store", None)
    if store is not None:
        store.submit(SystemLog(
            trace_id=request.state.trace_id, source="frontend", level="ERROR", category="error",
            business_module="frontend",
            message="浏览器脚本异常" if payload.kind == "script_error" else "浏览器未处理的异步异常",
            details=payload.model_dump(exclude_none=True),
        ))
    return Response(status_code=204)


def _process_log_response(page: ProcessLogPage) -> ProcessLogPageResponse:
    """把原始日志读取结果转换为 API 响应。

    Args:
        page: 带字节游标的日志窗口。
    """
    return ProcessLogPageResponse(
        segment=page.segment,
        file_size=page.file_size,
        modified_at=page.modified_at,
        lines=[ProcessLogLineResponse(offset=line.offset, text=line.text) for line in page.lines],
        next_before=page.next_before,
        next_after=page.next_after,
        has_more=page.has_more,
        reset=page.reset,
    )


@router.get("/api/system/process-logs/meta", dependencies=[Depends(require_permission("/api/system/logs", "read"))])
async def get_process_log_meta() -> ProcessLogMetaResponse:
    """返回可查看的进程控制台日志轮转段。

    Args:
        无。
    """
    segments = await asyncio.to_thread(available_process_log_segments)
    return ProcessLogMetaResponse(
        available=bool(segments),
        segments=[
            ProcessLogSegmentResponse(
                segment=segment,
                label="当前文件" if segment == "current" else f"轮转 {segment}",
                size=size,
                modified_at=modified_at,
            )
            for segment, _path, size, modified_at in segments
        ],
    )


@router.get("/api/system/process-logs", dependencies=[Depends(require_permission("/api/system/logs", "read"))])
async def get_process_logs(
    segment: str = Query(default="current", pattern=r"^(current|[1-9][0-9]?)$"),
    limit: int = Query(default=300, ge=50, le=1000),
    before: int | None = Query(default=None, ge=0),
    keyword: str | None = Query(default=None, max_length=120),
) -> ProcessLogPageResponse:
    """按尾部窗口向前读取进程控制台日志。

    Args:
        segment: 当前文件或轮转段。
        limit: 单次最多返回行数。
        before: 向前翻页的字节游标。
        keyword: 可选关键词过滤。
    """
    page = await asyncio.to_thread(read_process_log_tail, limit, before, keyword, segment)
    if page is None:
        raise HTTPException(404, "原始进程日志文件不存在。")
    return _process_log_response(page)


@router.get("/api/system/process-logs/live", dependencies=[Depends(require_permission("/api/system/logs", "read"))])
async def get_process_logs_live(
    after: int = Query(ge=0),
    segment: str = Query(default="current", pattern=r"^(current|[1-9][0-9]?)$"),
    limit: int = Query(default=300, ge=50, le=1000),
    keyword: str | None = Query(default=None, max_length=120),
) -> ProcessLogPageResponse:
    """读取字节游标之后的新增进程控制台日志。

    Args:
        after: 上次读取结束位置的字节偏移。
        segment: 当前文件或轮转段。
        limit: 单次最多返回行数。
        keyword: 可选关键词过滤。
    """
    page = await asyncio.to_thread(read_process_log_after, after, limit, keyword, segment)
    if page is None:
        raise HTTPException(404, "原始进程日志文件不存在。")
    return _process_log_response(page)


@router.get(LOG_PATH, dependencies=[Depends(require_permission("/api/system/logs", "read"))])
async def list_system_logs(request: Request, filters: Annotated[SystemLogQueryRequest, Query()]) -> SystemLogPageResponse:
    """查询系统日志。

    Args:
        request: 当前请求及运行中的日志存储。
        filters: 查询与分页条件。
    """
    store = getattr(request.app.state, "system_log_store", None)
    if store is None:
        raise HTTPException(503, "日志存储暂不可用。")
    since = filters.since or datetime.now(UTC) - timedelta(hours=filters.hours)
    until = filters.until
    if since.tzinfo is None or (until is not None and until.tzinfo is None):
        raise HTTPException(422, "查询时间须带时区。")
    if until is not None and until < since:
        raise HTTPException(422, "结束时间不能早于开始时间。")
    try:
        result = await store.search(LogSearch(
            since=since, until=until, level=filters.level, source=filters.source, category=filters.category,
            business_module=filters.business_module,
            trace_id=filters.trace_id, keyword=filters.keyword, offset=filters.offset, limit=filters.limit + 1,
        ))
    except OSError as exc:
        raise HTTPException(503, "日志存储暂不可用。") from exc
    records = result.records
    items = [SystemLogResponse.model_validate(record) for record in records[:filters.limit]]
    offset = filters.offset + filters.limit
    return SystemLogPageResponse(
        items=items, next_offset=offset if len(records) > filters.limit and offset <= 10000 else None,
        scan_limited=result.scan_limited,
    )
