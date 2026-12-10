from datetime import UTC, datetime

from sqlalchemy import DateTime, Index
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    """返回不带时区信息的 UTC 时间。

    Args:
        无。

    Returns:
        当前 UTC 时间。
    """
    return datetime.now(UTC).replace(tzinfo=None)


class ChatUsageRecord(SQLModel, table=True):
    """持久化每次新发起的问答使用记录。

    Args:
        run_id: 一次问答对应的 AG-UI Run ID。
        user_id: 发起问答的用户 ID。
        created_at: 问答发起时间，按 UTC 存储。
    """

    __tablename__ = "chat_usage_records"
    __table_args__ = (
        Index("ix_chat_usage_records_created_at", "created_at"),
        Index("ix_chat_usage_records_user_created", "user_id", "created_at"),
    )

    run_id: str = Field(primary_key=True)
    user_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class UserPresenceSession(SQLModel, table=True):
    """记录浏览器在线心跳会话。

    Args:
        user_id: 当前登录用户 ID。
        session_id: 浏览器标签页内的随机会话 ID。
        last_seen_at: 最近一次在线心跳时间，按 UTC 存储。
        created_at: 会话首次上线时间，按 UTC 存储。
    """

    __tablename__ = "user_presence_sessions"
    __table_args__ = (
        Index("ix_user_presence_sessions_user_id", "user_id"),
        Index("ix_user_presence_sessions_last_seen", "last_seen_at"),
    )

    user_id: str = Field(primary_key=True)
    session_id: str = Field(primary_key=True)
    last_seen_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
