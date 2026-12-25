from datetime import UTC, datetime
from uuid import uuid4

from loguru import logger
from sqlalchemy import func, or_
from sqlmodel import delete, select

from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    create_metadata_tables,
    uses_managed_postgres,
)
from deepclaw.web_backend.auth.models import AuthUser
from deepclaw.web_backend.chat_feedback.models import ChatMessageFeedback
from deepclaw.web_backend.chat_feedback.schemas import (
    ChatFeedbackItemResponse,
    ChatFeedbackPageResponse,
    ChatFeedbackThreadItemResponse,
    ChatFeedbackThreadResponse,
    ChatFeedbackUpsertResponse,
)
from deepclaw.web_backend.db import resolve_metadata_db_url

QUESTION_MAX_LENGTH = 4000
ANSWER_MAX_LENGTH = 12000


def _truncate(value: str, max_length: int) -> str:
    """按最大长度截断文本。

    Args:
        value: 原始文本。
        max_length: 允许保留的最大字符数。

    Returns:
        截断后的文本。
    """
    return value[:max_length]


def _as_utc(value: datetime) -> datetime:
    """把数据库中的无时区时间标记为 UTC 时间。

    Args:
        value: 从数据库读出的时间。

    Returns:
        带 UTC 时区的时间。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class ChatFeedbackStore:
    """读写聊天回答的点赞与点踩记录。

    Args:
        db_url: 可选元数据数据库地址，测试或独立调用时可显式传入。
    """

    def __init__(self, db_url: str | None = None) -> None:
        self.db_url = db_url or resolve_metadata_db_url()
        self.engine = create_async_engine_from_url(self.db_url)
        self.async_session = build_async_sessionmaker(self.engine)
        self._init_done = False

    async def initialize(self) -> None:
        """确保反馈表存在。

        Args:
            无。
        """
        if self._init_done:
            return
        if not uses_managed_postgres(self.db_url):
            async with self.engine.begin() as connection:
                await connection.run_sync(create_metadata_tables)
        self._init_done = True

    async def upsert_feedback(
        self,
        *,
        user_id: str,
        thread_id: str,
        answer_index: int,
        rating: str | None,
        question: str = "",
        answer: str = "",
        message_id: str | None = None,
        run_id: str | None = None,
    ) -> ChatFeedbackUpsertResponse:
        """写入、更新或取消一条回答评价。

        Args:
            user_id: 当前登录用户 ID。
            thread_id: 会话或线程 ID。
            answer_index: 该回答在会话内的序号。
            rating: 评价结果，留空表示取消已有评价。
            question: 对应的提问正文。
            answer: 对应的回答正文。
            message_id: 前端消息 ID。
            run_id: 可选的 AG-UI Run ID。

        Returns:
            本次操作后的评价状态。
        """
        await self.initialize()
        now = datetime.now(UTC).replace(tzinfo=None)
        async with self.async_session() as session:
            statement = select(ChatMessageFeedback).where(
                ChatMessageFeedback.user_id == user_id,
                ChatMessageFeedback.thread_id == thread_id,
                ChatMessageFeedback.answer_index == answer_index,
            )
            record = (await session.exec(statement)).first()
            if rating is None:
                if record is not None:
                    await session.delete(record)
                    await session.commit()
                return ChatFeedbackUpsertResponse(
                    thread_id=thread_id,
                    answer_index=answer_index,
                    rating=None,
                )

            if record is None:
                record = ChatMessageFeedback(
                    id=uuid4().hex,
                    user_id=user_id,
                    thread_id=thread_id,
                    answer_index=answer_index,
                    rating=rating,
                    question=_truncate(question, QUESTION_MAX_LENGTH),
                    answer=_truncate(answer, ANSWER_MAX_LENGTH),
                    message_id=message_id,
                    run_id=run_id,
                    created_at=now,
                    updated_at=now,
                )
            else:
                record.rating = rating
                record.question = _truncate(question, QUESTION_MAX_LENGTH)
                record.answer = _truncate(answer, ANSWER_MAX_LENGTH)
                record.message_id = message_id
                record.run_id = run_id
                record.updated_at = now
            session.add(record)
            await session.commit()

        return ChatFeedbackUpsertResponse(
            thread_id=thread_id,
            answer_index=answer_index,
            rating=rating,
        )

    async def list_thread_ratings(
        self,
        *,
        user_id: str,
        thread_id: str,
    ) -> ChatFeedbackThreadResponse:
        """读取当前用户在一个会话内的全部评价状态。

        Args:
            user_id: 当前登录用户 ID。
            thread_id: 会话或线程 ID。

        Returns:
            该会话内回答序号与评价结果的列表。
        """
        await self.initialize()
        statement = (
            select(
                ChatMessageFeedback.answer_index,
                ChatMessageFeedback.rating,
            )
            .where(
                ChatMessageFeedback.user_id == user_id,
                ChatMessageFeedback.thread_id == thread_id,
            )
            .order_by(ChatMessageFeedback.answer_index.asc())
        )
        async with self.async_session() as session:
            rows = (await session.exec(statement)).all()
        return ChatFeedbackThreadResponse(
            thread_id=thread_id,
            items=[
                ChatFeedbackThreadItemResponse(
                    answer_index=int(row[0]),
                    rating=row[1],
                )
                for row in rows
            ],
        )

    async def list_feedback(
        self,
        *,
        search: str = "",
        rating: str = "all",
        page: int = 1,
        page_size: int = 20,
    ) -> ChatFeedbackPageResponse:
        """分页读取全量回答反馈，供管理员排查回答质量。

        Args:
            search: 匹配提问、回答、用户名或显示名的搜索词。
            rating: 评价筛选，all 表示不筛选。
            page: 页码，从 1 开始。
            page_size: 每页记录数。

        Returns:
            回答反馈分页响应。
        """
        await self.initialize()
        normalized_search = search.strip()
        filters = []
        if normalized_search:
            pattern = f"%{normalized_search}%"
            filters.append(
                or_(
                    ChatMessageFeedback.question.ilike(pattern),
                    ChatMessageFeedback.answer.ilike(pattern),
                    AuthUser.username.ilike(pattern),
                    AuthUser.display_name.ilike(pattern),
                )
            )
        if rating in {"like", "dislike"}:
            filters.append(ChatMessageFeedback.rating == rating)

        statement = (
            select(
                ChatMessageFeedback.id,
                ChatMessageFeedback.user_id,
                ChatMessageFeedback.thread_id,
                ChatMessageFeedback.answer_index,
                ChatMessageFeedback.rating,
                ChatMessageFeedback.question,
                ChatMessageFeedback.answer,
                ChatMessageFeedback.created_at,
                ChatMessageFeedback.updated_at,
                AuthUser.username,
                AuthUser.display_name,
            )
            .outerjoin(AuthUser, AuthUser.user_id == ChatMessageFeedback.user_id)
            .where(*filters)
            .order_by(ChatMessageFeedback.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        count_statement = (
            select(func.count())
            .select_from(ChatMessageFeedback)
            .outerjoin(AuthUser, AuthUser.user_id == ChatMessageFeedback.user_id)
            .where(*filters)
        )
        like_statement = (
            select(func.count())
            .select_from(ChatMessageFeedback)
            .where(ChatMessageFeedback.rating == "like")
        )
        dislike_statement = (
            select(func.count())
            .select_from(ChatMessageFeedback)
            .where(ChatMessageFeedback.rating == "dislike")
        )

        async with self.async_session() as session:
            rows = (await session.exec(statement)).all()
            total = (await session.exec(count_statement)).one()
            like_count = (await session.exec(like_statement)).one()
            dislike_count = (await session.exec(dislike_statement)).one()

        items = [
            ChatFeedbackItemResponse(
                id=row[0],
                user_id=row[1],
                username=row[9] or row[1],
                display_name=row[10],
                thread_id=row[2],
                answer_index=int(row[3]),
                rating=row[4],
                question=row[5],
                answer=row[6],
                created_at=_as_utc(row[7]),
                updated_at=_as_utc(row[8]),
            )
            for row in rows
        ]
        return ChatFeedbackPageResponse(
            items=items,
            total=int(total),
            page=page,
            page_size=page_size,
            like_count=int(like_count),
            dislike_count=int(dislike_count),
        )

    async def delete_feedback_ids(self, ids: list[str]) -> int:
        """按记录 ID 批量删除回答反馈。

        Args:
            ids: 待删除的反馈记录 ID。

        Returns:
            实际删除的记录条数，不存在的 ID 直接忽略。
        """
        await self.initialize()
        if not ids:
            return 0
        async with self.async_session() as session:
            result = await session.exec(
                delete(ChatMessageFeedback).where(ChatMessageFeedback.id.in_(ids))
            )
            await session.commit()
        return int(result.rowcount or 0)

    async def close(self) -> None:
        """释放数据库连接池。

        Args:
            无。
        """
        await self.engine.dispose()


_chat_feedback_store: ChatFeedbackStore | None = None


def get_chat_feedback_store() -> ChatFeedbackStore:
    """返回进程内共享的聊天反馈存储。

    Args:
        无。

    Returns:
        聊天反馈存储实例。
    """
    global _chat_feedback_store
    if _chat_feedback_store is None:
        _chat_feedback_store = ChatFeedbackStore()
        logger.info("聊天反馈存储已初始化")
    return _chat_feedback_store
