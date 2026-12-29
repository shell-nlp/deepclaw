"""后台任务列表与取消接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from deepclaw.web_backend.agent.run_store import (
    RunStore,
    get_or_backfill_thread,
    get_run_store,
)
from deepclaw.web_backend.background_tasks.runtime import get_background_task_runtime
from deepclaw.web_backend.background_tasks.schemas import (
    BackgroundTaskDetailResponse,
    BackgroundTaskListResponse,
    BackgroundTaskResponse,
    iso_time,
)
from deepclaw.background_tasks.models import BackgroundTaskRecord
from deepclaw.web_backend.auth.dependencies import CurrentActor
from deepclaw.web_backend.auth.rbac.dependencies import require_permission
from deepclaw.web_backend.common.agui_runs import _actor_user_id


router = APIRouter(
    prefix="/api/agui",
    tags=["agui-background-tasks"],
)


def _task_response(task: BackgroundTaskRecord) -> BackgroundTaskResponse:
    """把领域任务记录转换为 API 响应。

    Args:
        task: 后台任务记录。
    """
    return BackgroundTaskResponse(
        task_id=task.task_id,
        tool_name=task.tool_name,
        agent_name=task.agent_name,
        title=task.title,
        summary=task.summary,
        status=task.status.value,
        error=task.error,
        created_at=iso_time(task.created_at),
        updated_at=iso_time(task.updated_at),
    )


def _task_detail_response(task: BackgroundTaskRecord) -> BackgroundTaskDetailResponse:
    """把领域任务记录转换为包含完整输出的详情响应。

    Args:
        task: 后台任务记录。
    """
    return BackgroundTaskDetailResponse(
        **_task_response(task).model_dump(),
        result_text=task.result_text,
    )


@router.get(
    "/background-tasks/{task_id}",
    response_model=BackgroundTaskDetailResponse,
    summary="查看后台任务详情",
    description="返回当前用户某个父 Thread 下后台任务的完整输出正文。",
)
async def get_background_task(
    task_id: str,
    thread_id: str = Query(..., description="父 Thread ID"),
    actor: CurrentActor = Depends(require_permission("/api/agui/runs", "read")),
    run_store: RunStore = Depends(get_run_store),
) -> BackgroundTaskDetailResponse:
    """查询指定后台任务的完整输出。

    Args:
        task_id: 后台任务 ID。
        thread_id: 父 AG-UI Thread ID。
        actor: 当前已认证用户。
        run_store: AG-UI Thread 存储。
    """
    parent = await get_or_backfill_thread(
        run_store,
        thread_id,
        user_id=_actor_user_id(actor),
    )
    if parent is None:
        raise HTTPException(status_code=404, detail="Thread 不存在。")
    runtime = get_background_task_runtime()
    task = await runtime.get_task(
        task_id,
        owner_user_id=parent.owner_user_id,
        parent_thread_id=thread_id,
    )
    if task is None:
        raise HTTPException(status_code=404, detail="后台任务不存在。")
    return _task_detail_response(task)


@router.get(
    "/background-tasks",
    response_model=BackgroundTaskListResponse,
    summary="查询后台任务",
    description="返回指定父 Thread 下属于当前用户的后台任务状态。",
)
@router.get(
    "/async-subagents",
    response_model=BackgroundTaskListResponse,
    include_in_schema=False,
    summary="查询后台任务（兼容旧路径）",
)
async def list_background_tasks(
    thread_id: str = Query(..., description="父 Thread ID"),
    actor: CurrentActor = Depends(require_permission("/api/agui/runs", "read")),
    run_store: RunStore = Depends(get_run_store),
) -> BackgroundTaskListResponse:
    """查询指定父 Thread 的后台任务列表。

    Args:
        thread_id: 父 AG-UI Thread ID。
        actor: 当前已认证用户。
        run_store: AG-UI Thread 存储。
    """
    parent = await get_or_backfill_thread(
        run_store,
        thread_id,
        user_id=_actor_user_id(actor),
    )
    if parent is None:
        raise HTTPException(status_code=404, detail="Thread 不存在。")
    runtime = get_background_task_runtime()
    tasks = await runtime.list_tasks(
        thread_id,
        parent.owner_user_id,
        limit=50,
    )
    return BackgroundTaskListResponse(
        thread_id=thread_id,
        items=[_task_response(task) for task in tasks],
    )


@router.post(
    "/background-tasks/{task_id}/cancel",
    response_model=BackgroundTaskResponse,
    summary="取消后台任务",
    description="取消当前用户某个父 Thread 下的后台任务。",
)
async def cancel_background_task(
    task_id: str,
    thread_id: str = Query(..., description="父 Thread ID"),
    actor: CurrentActor = Depends(require_permission("/api/agui/runs", "write")),
    run_store: RunStore = Depends(get_run_store),
) -> BackgroundTaskResponse:
    """取消指定的后台任务。

    Args:
        task_id: 后台任务 ID。
        thread_id: 父 AG-UI Thread ID。
        actor: 当前已认证用户。
        run_store: AG-UI Thread 存储。
    """
    parent = await get_or_backfill_thread(
        run_store,
        thread_id,
        user_id=_actor_user_id(actor),
    )
    if parent is None:
        raise HTTPException(status_code=404, detail="Thread 不存在。")
    runtime = get_background_task_runtime()
    task = await runtime.cancel_task(
        task_id,
        owner_user_id=parent.owner_user_id,
        parent_thread_id=thread_id,
        cancelled_by_user=True,
    )
    if task is None:
        raise HTTPException(status_code=404, detail="后台任务不存在。")
    return _task_response(task)