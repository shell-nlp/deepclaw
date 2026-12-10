from datetime import datetime

from pydantic import BaseModel, Field


class UsageOverviewResponse(BaseModel):
    """系统管理使用概览响应。

    Args:
        online_users: 最近活跃窗口内仍有效的登录用户数。
        total_usage: 系统累计问答次数。
        daily_usage: 上海时区今日发起的问答次数。
        monthly_usage: 上海时区本月发起的问答次数。
        online_window_seconds: 在线用户的心跳有效期。
        timezone: 日、月统计使用的 IANA 时区。
        generated_at: 本次统计生成时间。
    """

    online_users: int
    total_usage: int
    daily_usage: int
    monthly_usage: int
    online_window_seconds: int
    timezone: str
    generated_at: datetime


class PresenceHeartbeatRequest(BaseModel):
    """浏览器在线心跳请求。

    Args:
        session_id: 当前标签页内的随机会话 ID。
        active: 页面当前是否在线。
    """

    session_id: str = Field(min_length=8, max_length=128)
    active: bool = True


class PresenceHeartbeatResponse(BaseModel):
    """浏览器在线心跳响应。

    Args:
        online: 本次心跳登记后的在线状态。
    """

    online: bool


class AccountUsageItemResponse(BaseModel):
    """单个账号的使用量统计。

    Args:
        user_id: 用户 ID。
        username: 登录用户名。
        display_name: 可选显示名。
        role: 当前角色。
        is_active: 账号是否启用。
        online: 账号是否有有效在线心跳。
        daily_usage: 今日问答次数。
        monthly_usage: 本月问答次数。
        total_usage: 累计问答次数。
        last_used_at: 最近一次问答时间。
    """

    user_id: str
    username: str | None
    display_name: str | None
    role: str
    is_active: bool
    online: bool
    daily_usage: int
    monthly_usage: int
    total_usage: int
    last_used_at: datetime | None


class AccountUsagePageResponse(BaseModel):
    """账号使用量分页响应。

    Args:
        items: 当前页账号使用量。
        total: 匹配账号总数。
        page: 当前页码。
        page_size: 每页数量。
    """

    items: list[AccountUsageItemResponse]
    total: int
    page: int
    page_size: int
