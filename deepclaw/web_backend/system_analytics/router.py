from typing import Literal

from fastapi import APIRouter, Depends, Query

from deepclaw.web_backend.auth.dependencies import CurrentActor, require_authenticated_actor
from deepclaw.web_backend.auth.rbac.dependencies import require_permission
from deepclaw.web_backend.system_analytics.schemas import (
    AccountUsagePageResponse,
    PresenceHeartbeatRequest,
    PresenceHeartbeatResponse,
    UsageOverviewResponse,
)
from deepclaw.web_backend.system_analytics.store import SystemAnalyticsStore, get_system_analytics_store

router = APIRouter(prefix="/api/system/usage", tags=["system-usage"])


@router.post(
    "/heartbeat",
    response_model=PresenceHeartbeatResponse,
    summary="登记在线心跳",
    description="登录用户在页面可见时定期续期，在页面隐藏或关闭时主动下线。",
)
async def heartbeat(
    request: PresenceHeartbeatRequest,
    actor: CurrentActor = Depends(require_authenticated_actor),
    store: SystemAnalyticsStore = Depends(get_system_analytics_store),
) -> PresenceHeartbeatResponse:
    """登记当前浏览器标签页的在线状态。

    Args:
        request: 在线心跳请求。
        actor: 当前登录账号。
        store: 系统统计存储。

    Returns:
        本次心跳后的在线状态。
    """
    await store.set_presence(
        user_id=actor.user_id or "",
        session_id=request.session_id,
        active=request.active,
    )
    return PresenceHeartbeatResponse(online=request.active)


@router.get(
    "/overview",
    response_model=UsageOverviewResponse,
    summary="获取系统使用概览",
    description="返回当前在线用户数、今日问答次数和本月问答次数。",
)
async def get_usage_overview(
    actor: CurrentActor = Depends(require_permission("/api/system/usage/overview", "read")),
    store: SystemAnalyticsStore = Depends(get_system_analytics_store),
) -> UsageOverviewResponse:
    """读取系统管理使用概览。

    Args:
        actor: 当前已授权账号。
        store: 系统统计存储。

    Returns:
        在线用户及问答使用概览。
    """
    del actor
    return await store.get_overview()


@router.get(
    "/accounts",
    response_model=AccountUsagePageResponse,
    summary="获取账号使用量",
    description="按账号返回今日、本月和累计问答次数，默认按累计使用量降序排列。",
)
async def list_account_usage(
    actor: CurrentActor = Depends(
        require_permission("/api/system/usage/accounts", "read")
    ),
    search: str = Query(default="", max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: Literal[
        "daily_usage",
        "monthly_usage",
        "total_usage",
        "last_used_at",
    ] = Query(default="total_usage"),
    store: SystemAnalyticsStore = Depends(get_system_analytics_store),
) -> AccountUsagePageResponse:
    """分页读取账号使用量。

    Args:
        actor: 当前已授权账号。
        search: 用户名或显示名搜索词。
        page: 当前页码。
        page_size: 每页账号数。
        sort_by: 排序字段。
        store: 系统统计存储。

    Returns:
        账号使用量分页响应。
    """
    del actor
    return await store.list_account_usage(
        search=search,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
    )
