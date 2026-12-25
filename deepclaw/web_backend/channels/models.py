from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field as PydanticField
from sqlalchemy import JSON, Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


ReplyMode = Literal["final", "streaming"]
AgentEventType = Literal[
    "token",
    "reasoning",
    "tool_calls",
    "tool_output",
    "__interrupt__",
    "custom",
    "messages_snapshot",
    "run_finished",
]
MessageStatus = Literal["received", "processing", "done", "failed"]


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class ChannelUser(SQLModel, table=True):
    __tablename__ = "channel_users"
    __table_args__ = (
        UniqueConstraint("channel", "channel_user_id", name="uq_channel_user"),
    )

    id: int | None = Field(default=None, primary_key=True)
    channel: str = Field(index=True)
    channel_user_id: str = Field(index=True)
    user_id: str = Field(index=True)
    display_name: str | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class ChannelSession(SQLModel, table=True):
    __tablename__ = "channel_sessions"
    __table_args__ = (
        UniqueConstraint(
            "channel",
            "channel_conversation_id",
            "channel_user_id",
            name="uq_channel_session",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    channel: str = Field(index=True)
    channel_conversation_id: str = Field(index=True)
    channel_user_id: str = Field(index=True)
    user_id: str = Field(index=True)
    manager_user_id: str = Field(index=True)
    binding_id: int | None = Field(default=None, index=True)
    session_id: str = Field(index=True, unique=True)
    reply_mode: str = Field(default="final")
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class ChannelMessageRecord(SQLModel, table=True):
    __tablename__ = "channel_message_records"
    __table_args__ = (
        UniqueConstraint("channel", "message_id", name="uq_channel_message"),
    )

    id: int | None = Field(default=None, primary_key=True)
    channel: str = Field(index=True)
    message_id: str = Field(index=True)
    channel_conversation_id: str = Field(index=True)
    channel_user_id: str = Field(index=True)
    status: str = Field(default="received")
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class ChannelRuntimeState(SQLModel, table=True):
    __tablename__ = "channel_runtime_states"
    __table_args__ = (
        UniqueConstraint("channel", "state_key", name="uq_channel_runtime_state"),
    )

    id: int | None = Field(default=None, primary_key=True)
    channel: str = Field(index=True)
    state_key: str = Field(default="default", index=True)
    data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class ChannelBinding(SQLModel, table=True):
    __tablename__ = "channel_bindings"

    id: int | None = Field(default=None, primary_key=True)
    channel: str = Field(index=True)
    owner_user_id: str = Field(index=True)
    manager_user_id: str = Field(index=True)
    status: str = Field(default="active", index=True)
    display_name: str | None = None
    credentials: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    config: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    runtime_state: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class ChannelMessage(BaseModel):
    channel: str
    message_id: str
    channel_user_id: str
    channel_conversation_id: str
    text: str
    user_id: str | None = None
    manager_user_id: str | None = None
    binding_id: int | None = None
    reply_mode: ReplyMode | None = None
    message_type: str = "text"
    raw: dict[str, Any] | None = None


class AgentEvent(BaseModel):
    event: AgentEventType = "token"
    data: Any | None = None
    event_id: str | None = None


class ToolCallState(BaseModel):
    """渠道回复中展示的单次工具调用状态。"""

    name: str
    status: Literal["running", "completed"] = "running"


class ReplyState(BaseModel):
    """渠道流式回复的完整状态：正文、思考过程与工具调用。"""

    text: str = ""
    reasoning: str = ""
    tool_calls: list[ToolCallState] = PydanticField(default_factory=list)


class ChannelSessionUpdate(BaseModel):
    reply_mode: ReplyMode | None = None


class ChannelSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel: str
    channel_conversation_id: str
    channel_user_id: str
    user_id: str
    manager_user_id: str
    session_id: str
    reply_mode: str
    created_at: datetime
    updated_at: datetime


class ChannelSessionList(BaseModel):
    items: list[ChannelSessionRead] = PydanticField(default_factory=list)
    total: int = 0


class ChannelBindingRead(BaseModel):
    """渠道绑定读模型。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    channel: str
    owner_user_id: str
    manager_user_id: str
    status: str
    display_name: str | None = None
    credentials: dict[str, Any] = PydanticField(default_factory=dict)
    config: dict[str, Any] = PydanticField(default_factory=dict)
    runtime_state: dict[str, Any] = PydanticField(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ChannelBindingList(BaseModel):
    """渠道绑定列表响应。"""

    items: list[ChannelBindingRead] = PydanticField(default_factory=list)
    total: int = 0


class ChannelBindingDeleteResult(BaseModel):
    """按绑定 ID 删除渠道绑定的结果。"""

    binding_id: int
    deleted: bool


class ChannelEventAccepted(BaseModel):
    """渠道事件接收确认。"""

    status: str = "accepted"
