"""后台任务 API 数据模型。"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field


def iso_time(value: float | None) -> str | None:
    """把 Unix 时间戳转换为 UTC ISO 字符串。

    Args:
        value: Unix 时间戳；为空时返回 None。
    """
    if value is None:
        return None
    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")


class BackgroundTaskResponse(BaseModel):
    """父 Thread 下单个后台任务的状态响应。"""

    task_id: str
    tool_name: str
    agent_name: str
    title: str
    summary: str | None = None
    status: str
    error: str | None = None
    run_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class BackgroundTaskDetailResponse(BackgroundTaskResponse):
    """单个后台任务的详情响应，包含完整输出正文。"""

    result_text: str | None = None


class BackgroundTaskListResponse(BaseModel):
    """父 Thread 下的后台任务列表响应。"""

    thread_id: str
    items: list[BackgroundTaskResponse] = Field(default_factory=list)