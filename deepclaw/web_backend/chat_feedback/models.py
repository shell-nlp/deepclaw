from datetime import datetime

from sqlalchemy import DateTime, Index, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from deepclaw.web_backend.auth.models import utc_now


class ChatMessageFeedback(SQLModel, table=True):
    """记录用户对单条聊天回答的点赞或点踩。

    Args:
        id: 反馈记录主键。
        user_id: 提交反馈的用户 ID。
        thread_id: 会话或线程 ID。
        answer_index: 该回答在会话内的序号，从 0 开始。
        rating: 评价结果，取值为 like 或 dislike。
        question: 对应的提问正文，存储时截断。
        answer: 对应的回答正文，存储时截断。
        message_id: 前端消息 ID，仅作记录。
        run_id: 可选的 AG-UI Run ID。
        created_at: 首次评价时间，按 UTC 存储。
        updated_at: 最近一次评价时间，按 UTC 存储。
    """

    __tablename__ = "chat_message_feedback"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "thread_id",
            "answer_index",
            name="uq_chat_message_feedback_target",
        ),
        Index("ix_chat_message_feedback_created_at", "created_at"),
        Index("ix_chat_message_feedback_rating", "rating"),
    )

    id: str = Field(primary_key=True, max_length=32)
    user_id: str = Field(index=True, max_length=128)
    thread_id: str = Field(index=True, max_length=255)
    answer_index: int = Field(default=0)
    rating: str = Field(max_length=16)
    question: str = Field(default="", sa_type=Text)
    answer: str = Field(default="", sa_type=Text)
    message_id: str | None = Field(default=None, max_length=255)
    run_id: str | None = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
