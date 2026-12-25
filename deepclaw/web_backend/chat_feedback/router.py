from typing import Literal

from fastapi import APIRouter, Depends, Query

from deepclaw.web_backend.auth.dependencies import CurrentActor
from deepclaw.web_backend.auth.rbac.dependencies import require_permission
from deepclaw.web_backend.chat_feedback.schemas import (
    ChatFeedbackDeleteRequest,
    ChatFeedbackDeleteResponse,
    ChatFeedbackPageResponse,
    ChatFeedbackThreadResponse,
    ChatFeedbackUpsertRequest,
    ChatFeedbackUpsertResponse,
)
from deepclaw.web_backend.chat_feedback.store import (
    ChatFeedbackStore,
    get_chat_feedback_store,
)

router = APIRouter(tags=["chat-feedback"])


@router.post(
    "/api/chat/feedback",
    response_model=ChatFeedbackUpsertResponse,
    summary="提交回答反馈",
    description="对指定会话中的某条回答点赞或点踩，留空 rating 表示取消该评价。",
)
async def submit_chat_feedback(
    request: ChatFeedbackUpsertRequest,
    actor: CurrentActor = Depends(require_permission("/api/chat/feedback", "write")),
    store: ChatFeedbackStore = Depends(get_chat_feedback_store),
) -> ChatFeedbackUpsertResponse:
    """写入、更新或取消当前用户对一条回答的评价。

    Args:
        request: 回答反馈提交请求。
        actor: 当前已授权账号。
        store: 聊天反馈存储。

    Returns:
        本次操作后的评价状态。
    """
    return await store.upsert_feedback(
        user_id=actor.user_id or "",
        thread_id=request.thread_id,
        answer_index=request.answer_index,
        rating=request.rating,
        question=request.question,
        answer=request.answer,
        message_id=request.message_id,
        run_id=request.run_id,
    )


@router.get(
    "/api/chat/feedback",
    response_model=ChatFeedbackThreadResponse,
    summary="读取会话内的回答反馈",
    description="返回当前用户在指定会话中已提交的评价，用于刷新后恢复按钮选中态。",
)
async def list_thread_feedback(
    thread_id: str = Query(min_length=1, max_length=255),
    actor: CurrentActor = Depends(require_permission("/api/chat/feedback", "read")),
    store: ChatFeedbackStore = Depends(get_chat_feedback_store),
) -> ChatFeedbackThreadResponse:
    """读取当前用户在指定会话内的评价状态。

    Args:
        thread_id: 会话或线程 ID。
        actor: 当前已授权账号。
        store: 聊天反馈存储。

    Returns:
        该会话内回答序号与评价结果的列表。
    """
    return await store.list_thread_ratings(
        user_id=actor.user_id or "",
        thread_id=thread_id,
    )


@router.get(
    "/api/system/chat-feedback",
    response_model=ChatFeedbackPageResponse,
    summary="查看回答反馈",
    description="管理员按关键词与评价结果分页查看用户的点赞与点踩记录。",
)
async def list_chat_feedback(
    actor: CurrentActor = Depends(
        require_permission("/api/system/chat-feedback", "read")
    ),
    search: str = Query(default="", max_length=64),
    rating: Literal["all", "like", "dislike"] = Query(default="all"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    store: ChatFeedbackStore = Depends(get_chat_feedback_store),
) -> ChatFeedbackPageResponse:
    """分页读取全量回答反馈。

    Args:
        actor: 当前已授权账号。
        search: 提问、回答、用户名或显示名搜索词。
        rating: 评价筛选，all 表示不筛选。
        page: 当前页码。
        page_size: 每页记录数。
        store: 聊天反馈存储。

    Returns:
        回答反馈分页响应。
    """
    del actor
    return await store.list_feedback(
        search=search,
        rating=rating,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/api/system/chat-feedback/delete",
    response_model=ChatFeedbackDeleteResponse,
    summary="删除回答反馈",
    description="管理员按记录 ID 批量删除回答反馈，不存在的记录直接忽略。",
)
async def delete_chat_feedback(
    request: ChatFeedbackDeleteRequest,
    actor: CurrentActor = Depends(
        require_permission("/api/system/chat-feedback/delete", "write")
    ),
    store: ChatFeedbackStore = Depends(get_chat_feedback_store),
) -> ChatFeedbackDeleteResponse:
    """批量删除指定的回答反馈记录。

    Args:
        request: 回答反馈删除请求。
        actor: 当前已授权账号。
        store: 聊天反馈存储。

    Returns:
        实际删除的记录条数。
    """
    del actor
    deleted_count = await store.delete_feedback_ids(request.ids)
    return ChatFeedbackDeleteResponse(deleted_count=deleted_count)
