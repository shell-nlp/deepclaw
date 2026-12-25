import asyncio
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from deepclaw.common.object_storage import create_object_storage
from deepclaw.middleware.cron.executor import BUCKET, MIME_TYPES, artifact_key, deliver
from deepclaw.middleware.cron.schedule_store import get_schedule_store
from deepclaw.middleware.cron.schemas import (
    NotificationsResponse,
    ScheduleRequest,
    ScheduleResponse,
    ScheduleRunResponse,
)
from deepclaw.settings import settings
from deepclaw.web_backend.auth.dependencies import CurrentActor
from deepclaw.web_backend.auth.rbac.dependencies import require_permission

router = APIRouter(prefix="/api/schedules", tags=["schedules"])


class MarkReadRequest(BaseModel):
    ids: list[str] = Field(max_length=50)


class ScheduleEnabledRequest(BaseModel):
    enabled: bool


@router.get("", response_model=list[ScheduleResponse])
async def list_schedules(actor: CurrentActor = Depends(require_permission("/api/schedules", "read"))):
    """列出本人定时任务。

    Args:
        actor: 已认证用户。
    """
    return await get_schedule_store().list_jobs(actor.user_id)


@router.post("", response_model=ScheduleResponse, status_code=201)
async def create_schedule(body: ScheduleRequest, actor: CurrentActor = Depends(require_permission("/api/schedules", "write"))):
    """创建定时任务。

    Args:
        body: 任务设置。
        actor: 已认证用户。
    """
    try:
        return await get_schedule_store().save(actor.user_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/{job_id}", response_model=ScheduleResponse)
async def update_schedule(job_id: str, body: ScheduleRequest, actor: CurrentActor = Depends(require_permission("/api/schedules", "write"))):
    """保存本人任务的设置。

    Args:
        job_id: 任务 ID。
        body: 完整任务设置。
        actor: 已认证用户。
    """
    try:
        return await get_schedule_store().save(actor.user_id, body, job_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{job_id}", status_code=204)
async def delete_schedule(job_id: str, actor: CurrentActor = Depends(require_permission("/api/schedules", "write"))):
    """删除本人任务。

    Args:
        job_id: 任务 ID。
        actor: 已认证用户。
    """
    try:
        await get_schedule_store().remove(actor.user_id, job_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/{job_id}/enabled", response_model=ScheduleResponse)
async def set_schedule_enabled(
    job_id: str, body: ScheduleEnabledRequest,
    actor: CurrentActor = Depends(require_permission("/api/schedules", "write")),
):
    """暂停或启动本人任务。

    Args:
        job_id: 任务 ID。
        body: 目标启停状态。
        actor: 已认证用户。
    """
    try:
        return await get_schedule_store().set_enabled(actor.user_id, job_id, body.enabled)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{job_id}/runs", response_model=NotificationsResponse)
async def get_schedule_runs(
    job_id: str,
    before: str | None = None,
    actor: CurrentActor = Depends(require_permission("/api/schedules", "read")),
):
    """查询指定任务的全部执行记录。

    Args:
        job_id: 目标任务 ID。
        before: 上一页最后一条运行记录 ID。
        actor: 已认证用户。
    """
    return await get_schedule_store().job_runs(actor.user_id, job_id, before)


@router.post("/{job_id}/run", response_model=ScheduleRunResponse, status_code=202)
async def run_schedule_now(
    job_id: str,
    http_request: Request,
    actor: CurrentActor = Depends(require_permission("/api/schedules", "write")),
):
    """立即执行一次任务，用于验证当前任务配置。

    Args:
        job_id: 待测试的任务 ID。
        http_request: 当前 FastAPI 请求。
        actor: 已认证用户。
    """
    store = get_schedule_store()
    runner = getattr(http_request.app.state, "schedule_agent_runner", None)
    if runner is None:
        raise HTTPException(status_code=503, detail="定时任务运行时尚未就绪。")
    try:
        run, task = await store.create_manual_run(actor.user_id, job_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    background_task = asyncio.create_task(deliver(store, run, task, agent_runner=runner))
    manual_tasks = http_request.app.state.manual_schedule_tasks
    manual_tasks.add(background_task)
    background_task.add_done_callback(manual_tasks.discard)
    return run.response()


@router.get("/notifications", response_model=NotificationsResponse)
async def get_notifications(
    before: str | None = None, actor: CurrentActor = Depends(require_permission("/api/schedules", "read")),
    *, job_id: str | None = None,
):
    """获取带执行时间的任务结果。

    Args:
        before: 上一批最后一条结果的 ID。
        actor: 已认证用户。
        job_id: 可选的任务 ID。
    """
    return await get_schedule_store().notifications(actor.user_id, before, job_id=job_id)


@router.post("/notifications/read", status_code=204)
async def mark_notifications_read(body: MarkReadRequest, actor: CurrentActor = Depends(require_permission("/api/schedules", "read"))):
    """标记已查看的任务通知。

    Args:
        body: 要标记的通知 ID。
        actor: 已认证用户。
    """
    await get_schedule_store().mark_read(actor.user_id, body.ids)


@router.get("/notifications/{run_id}/file")
async def download_result(run_id: str, actor: CurrentActor = Depends(require_permission("/api/schedules", "read"))):
    """下载本人任务产物。

    Args:
        run_id: 任务执行 ID。
        actor: 已认证用户。
    """
    run = await get_schedule_store().artifact(actor.user_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="找不到任务文件。")
    extension = run.filename.rsplit(".", 1)[-1]
    try:
        data = await asyncio.to_thread(
            create_object_storage(settings).get_bytes, BUCKET, artifact_key(run, extension),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="找不到任务文件。") from exc
    return Response(data, media_type=MIME_TYPES[extension], headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(run.filename, safe='')}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.delete("/notifications/{run_id}", status_code=204)
async def delete_notification(run_id: str, actor: CurrentActor = Depends(require_permission("/api/schedules", "write"))):
    """从通知列表隐藏本人已完成的任务通知。

    Args:
        run_id: 任务执行 ID。
        actor: 已认证用户。
    """
    try:
        await get_schedule_store().delete_notification(actor.user_id, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

