from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChatFeedbackUpsertRequest(BaseModel):
    """聊天回答反馈提交请求。

    Args:
        thread_id: 会话或线程 ID。
        answer_index: 该回答在会话内的序号，从 0 开始。
        rating: 评价结果，留空表示取消已有评价。
        question: 对应的提问正文。
        answer: 对应的回答正文。
        message_id: 前端消息 ID，仅作记录。
        run_id: 可选的 AG-UI Run ID。
    """

    thread_id: str = Field(min_length=1, max_length=255)
    answer_index: int = Field(ge=0)
    rating: Literal["like", "dislike"] | None = None
    question: str = ""
    answer: str = ""
    message_id: str | None = None
    run_id: str | None = None


class ChatFeedbackUpsertResponse(BaseModel):
    """聊天回答反馈提交响应。

    Args:
        thread_id: 会话或线程 ID。
        answer_index: 该回答在会话内的序号。
        rating: 当前评价结果，为空表示已取消。
    """

    thread_id: str
    answer_index: int
    rating: Literal["like", "dislike"] | None


class ChatFeedbackThreadItemResponse(BaseModel):
    """会话内单条回答的评价状态。

    Args:
        answer_index: 该回答在会话内的序号。
        rating: 该回答当前的评价结果。
    """

    answer_index: int
    rating: Literal["like", "dislike"]


class ChatFeedbackThreadResponse(BaseModel):
    """当前用户在指定会话内的评价状态列表。

    Args:
        thread_id: 会话或线程 ID。
        items: 该会话内已有的评价记录。
    """

    thread_id: str
    items: list[ChatFeedbackThreadItemResponse]


class ChatFeedbackItemResponse(BaseModel):
    """管理端展示的单条回答反馈。

    Args:
        id: 反馈记录 ID。
        user_id: 提交反馈的用户 ID。
        username: 登录用户名，账号已删除时回退为用户 ID。
        display_name: 可选显示名。
        thread_id: 会话或线程 ID。
        answer_index: 该回答在会话内的序号。
        rating: 评价结果。
        question: 对应的提问正文。
        answer: 对应的回答正文。
        created_at: 首次评价时间，带 UTC 时区。
        updated_at: 最近一次评价时间，带 UTC 时区。
    """

    id: str
    user_id: str
    username: str | None
    display_name: str | None
    thread_id: str
    answer_index: int
    rating: Literal["like", "dislike"]
    question: str
    answer: str
    created_at: datetime
    updated_at: datetime


class ChatFeedbackPageResponse(BaseModel):
    """回答反馈分页响应。

    Args:
        items: 当前页反馈记录。
        total: 命中筛选条件的记录总数。
        page: 当前页码。
        page_size: 每页记录数。
        like_count: 全表点赞总数。
        dislike_count: 全表点踩总数。
    """

    items: list[ChatFeedbackItemResponse]
    total: int
    page: int
    page_size: int
    like_count: int
    dislike_count: int


class ChatFeedbackDeleteRequest(BaseModel):
    """回答反馈删除请求。

    Args:
        ids: 待删除的反馈记录 ID，单次最多 200 条。
    """

    ids: list[str] = Field(min_length=1, max_length=200)


class ChatFeedbackDeleteResponse(BaseModel):
    """回答反馈删除响应。

    Args:
        deleted_count: 实际删除的记录条数。
    """

    deleted_count: int
