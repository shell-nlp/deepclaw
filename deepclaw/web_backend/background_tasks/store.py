"""后台任务的 SQLModel 持久化实现。"""

from __future__ import annotations

import asyncio
from functools import lru_cache
import time
from typing import Any

from sqlalchemy import Column, JSON, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Field, SQLModel, select

from deepclaw.background_tasks.models import (
    ACTIVE_BACKGROUND_TASK_STATUSES,
    TERMINAL_BACKGROUND_TASK_STATUSES,
    BackgroundTaskRecord,
    BackgroundTaskStatus,
)
from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    uses_managed_postgres,
)
from deepclaw.web_backend.db import resolve_metadata_db_url


class BackgroundTaskRow(SQLModel, table=True):
    """后台任务的数据库记录。"""

    __tablename__ = "background_tasks"

    task_id: str = Field(primary_key=True, max_length=128)
    parent_thread_id: str = Field(index=True, max_length=128)
    owner_user_id: str = Field(index=True, max_length=128)
    tool_name: str = Field(max_length=256)
    agent_name: str = Field(max_length=256)
    title: str = Field(max_length=512)
    status: str = Field(default=BackgroundTaskStatus.PENDING.value, max_length=32)
    parent_tool_call_id: str | None = Field(default=None, max_length=256)
    idempotency_key: str | None = Field(default=None, max_length=256, unique=True)
    summary: str | None = Field(default=None)
    result_text: str | None = Field(default=None)
    error: str | None = Field(default=None)
    metadata_payload: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    notification_delivered_at: float | None = Field(default=None)
    worker_id: str | None = Field(default=None, max_length=128)
    heartbeat_at: float | None = Field(default=None)
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    started_at: float | None = Field(default=None)
    finished_at: float | None = Field(default=None)


def _row_to_record(row: BackgroundTaskRow) -> BackgroundTaskRecord:
    """将 ORM 行转换为领域记录。

    Args:
        row: 后台任务 ORM 行。
    """
    status = BackgroundTaskStatus(row.status)
    return BackgroundTaskRecord(
        task_id=row.task_id,
        parent_thread_id=row.parent_thread_id,
        owner_user_id=row.owner_user_id,
        tool_name=row.tool_name,
        agent_name=row.agent_name,
        title=row.title,
        status=status,
        parent_tool_call_id=row.parent_tool_call_id,
        idempotency_key=row.idempotency_key,
        summary=row.summary,
        result_text=row.result_text,
        error=row.error,
        metadata=dict(row.metadata_payload or {}),
        notification_delivered_at=row.notification_delivered_at,
        worker_id=row.worker_id,
        heartbeat_at=row.heartbeat_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _record_to_row(record: BackgroundTaskRecord) -> BackgroundTaskRow:
    """将领域记录转换为 ORM 行。

    Args:
        record: 后台任务领域记录。
    """
    return BackgroundTaskRow(
        task_id=record.task_id,
        parent_thread_id=record.parent_thread_id,
        owner_user_id=record.owner_user_id,
        tool_name=record.tool_name,
        agent_name=record.agent_name,
        title=record.title,
        status=record.status.value,
        parent_tool_call_id=record.parent_tool_call_id,
        idempotency_key=record.idempotency_key,
        summary=record.summary,
        result_text=record.result_text,
        error=record.error,
        metadata_payload=dict(record.metadata or {}),
        notification_delivered_at=record.notification_delivered_at,
        worker_id=record.worker_id,
        heartbeat_at=record.heartbeat_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
    )


def _copy_record_to_row(record: BackgroundTaskRecord, row: BackgroundTaskRow) -> None:
    """把领域记录的可变字段同步到已有 ORM 行。

    Args:
        record: 最新领域记录。
        row: 待更新的 ORM 行。
    """
    row.parent_thread_id = record.parent_thread_id
    row.owner_user_id = record.owner_user_id
    row.tool_name = record.tool_name
    row.agent_name = record.agent_name
    row.title = record.title
    row.status = record.status.value
    row.parent_tool_call_id = record.parent_tool_call_id
    row.idempotency_key = record.idempotency_key
    row.summary = record.summary
    row.result_text = record.result_text
    row.error = record.error
    row.metadata_payload = dict(record.metadata or {})
    row.notification_delivered_at = record.notification_delivered_at
    row.worker_id = record.worker_id
    row.heartbeat_at = record.heartbeat_at
    row.created_at = record.created_at
    row.updated_at = record.updated_at
    row.started_at = record.started_at
    row.finished_at = record.finished_at


def _ensure_background_task_columns(sync_connection: Any) -> None:
    """为旧版 SQLite/PostgreSQL 开发表补齐后台任务租约列。

    Args:
        sync_connection: SQLAlchemy 同步连接。
    """
    columns = {
        item["name"]
        for item in inspect(sync_connection).get_columns("background_tasks")
    }
    if "worker_id" not in columns:
        sync_connection.execute(
            text("ALTER TABLE background_tasks ADD COLUMN worker_id VARCHAR(128)")
        )
    if "heartbeat_at" not in columns:
        sync_connection.execute(
            text("ALTER TABLE background_tasks ADD COLUMN heartbeat_at FLOAT")
        )


class SqlBackgroundTaskStore:
    """后台任务的 SQLite / PostgreSQL 持久化实现。"""

    def __init__(self, db_url: str):
        """创建数据库存储。

        Args:
            db_url: 统一元数据数据库连接地址。
        """
        self.db_url = db_url
        self.engine = create_async_engine_from_url(db_url)
        self.sessions = build_async_sessionmaker(self.engine)
        self._initialized = False
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """幂等创建后台任务表。

        Args:
            无。
        """
        async with self._lock:
            if self._initialized:
                return
            async with self.sessions() as session:
                connection = await session.connection()
                if connection.dialect.name == "sqlite":
                    await session.exec(text("BEGIN IMMEDIATE"))
                else:
                    await session.exec(text("SELECT pg_advisory_xact_lock(1938317045)"))
                if not uses_managed_postgres(self.db_url):
                    await connection.run_sync(
                        BackgroundTaskRow.__table__.create,
                        checkfirst=True,
                    )
                    await connection.run_sync(_ensure_background_task_columns)
                await session.commit()
            self._initialized = True

    async def create_task(self, task: BackgroundTaskRecord) -> bool:
        """创建后台任务。

        Args:
            task: 待写入的任务记录。
        """
        await self.initialize()
        async with self.sessions() as session:
            session.add(_record_to_row(task))
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                return False
        return True

    async def get_task(self, task_id: str) -> BackgroundTaskRecord | None:
        """按任务 ID 读取任务。

        Args:
            task_id: 后台任务 ID。
        """
        await self.initialize()
        async with self.sessions() as session:
            row = await session.get(BackgroundTaskRow, task_id)
            return _row_to_record(row) if row is not None else None

    async def find_by_idempotency_key(self, key: str) -> BackgroundTaskRecord | None:
        """按幂等键查找任务。

        Args:
            key: 幂等键。
        """
        await self.initialize()
        async with self.sessions() as session:
            statement = select(BackgroundTaskRow).where(
                BackgroundTaskRow.idempotency_key == key
            )
            result = await session.exec(statement)
            row = result.first()
            return _row_to_record(row) if row is not None else None

    async def save_task(self, task: BackgroundTaskRecord) -> None:
        """保存任务最新状态。

        Args:
            task: 后台任务记录。
        """
        await self.initialize()
        async with self.sessions() as session:
            row = await session.get(BackgroundTaskRow, task.task_id)
            if row is None:
                session.add(_record_to_row(task))
            else:
                _copy_record_to_row(task, row)
                session.add(row)
            await session.commit()

    async def touch_task(
        self,
        task_id: str,
        *,
        worker_id: str,
        heartbeat_at: float,
    ) -> None:
        """刷新本进程正在执行任务的租约心跳。

        Args:
            task_id: 后台任务 ID。
            worker_id: 当前执行进程标识。
            heartbeat_at: 最新心跳时间戳。
        """
        await self.initialize()
        active_values = [status.value for status in ACTIVE_BACKGROUND_TASK_STATUSES]
        async with self.sessions() as session:
            row = await session.get(BackgroundTaskRow, task_id)
            if row is None or row.worker_id != worker_id or row.status not in active_values:
                return
            row.heartbeat_at = heartbeat_at
            session.add(row)
            await session.commit()

    async def list_tasks_by_parent(
        self,
        parent_thread_id: str,
        owner_user_id: str,
        *,
        limit: int = 50,
    ) -> list[BackgroundTaskRecord]:
        """按创建时间倒序列出父 Thread 下的任务。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大返回数量。
        """
        await self.initialize()
        safe_limit = max(1, min(limit, 200))
        statement = (
            select(BackgroundTaskRow)
            .where(BackgroundTaskRow.parent_thread_id == parent_thread_id)
            .where(BackgroundTaskRow.owner_user_id == owner_user_id)
            .order_by(BackgroundTaskRow.created_at.desc())
            .limit(safe_limit)
        )
        async with self.sessions() as session:
            result = await session.exec(statement)
            return [_row_to_record(row) for row in result.all()]

    async def claim_pending_notifications(
        self,
        parent_thread_id: str,
        owner_user_id: str,
        *,
        limit: int = 20,
    ) -> list[BackgroundTaskRecord]:
        """领取尚未投递的终态任务，并在同一事务中标记已投递。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大领取数量。
        """
        await self.initialize()
        safe_limit = max(1, min(limit, 100))
        terminal_values = [status.value for status in TERMINAL_BACKGROUND_TASK_STATUSES]
        async with self.sessions() as session:
            connection = await session.connection()
            if connection.dialect.name == "sqlite":
                await session.exec(text("BEGIN IMMEDIATE"))
            statement = (
                select(BackgroundTaskRow)
                .where(BackgroundTaskRow.parent_thread_id == parent_thread_id)
                .where(BackgroundTaskRow.owner_user_id == owner_user_id)
                .where(BackgroundTaskRow.status.in_(terminal_values))
                .where(BackgroundTaskRow.notification_delivered_at.is_(None))
                .order_by(BackgroundTaskRow.created_at.asc())
                .limit(safe_limit)
            )
            if connection.dialect.name != "sqlite":
                statement = statement.with_for_update(skip_locked=True)
            result = await session.exec(statement)
            rows = list(result.all())
            now = time.time()
            for row in rows:
                row.notification_delivered_at = now
                session.add(row)
            await session.commit()
            return [_row_to_record(row) for row in rows]

    async def recover_incomplete_tasks(self, *, stale_before: float | None = None) -> int:
        """将进程重启前遗留的活跃任务标记为取消。

        Args:
            stale_before: 只恢复心跳早于该时间戳的任务；为空时恢复全部活跃任务。
        """
        await self.initialize()
        active_values = [status.value for status in ACTIVE_BACKGROUND_TASK_STATUSES]
        now = time.time()
        async with self.sessions() as session:
            statement = select(BackgroundTaskRow).where(
                BackgroundTaskRow.status.in_(active_values)
            )
            if stale_before is not None:
                statement = statement.where(
                    (BackgroundTaskRow.heartbeat_at.is_(None))
                    | (BackgroundTaskRow.heartbeat_at < stale_before)
                )
            result = await session.exec(statement)
            rows = list(result.all())
            for row in rows:
                row.status = BackgroundTaskStatus.CANCELLED.value
                row.error = "服务重启，后台任务已中断。"
                row.updated_at = now
                row.finished_at = now
                session.add(row)
            await session.commit()
            return len(rows)

    async def close(self) -> None:
        """释放数据库连接池。

        Args:
            无。
        """
        await self.engine.dispose()


@lru_cache(maxsize=1)
def get_background_task_store() -> SqlBackgroundTaskStore:
    """获取当前进程的后台任务存储单例。

    Args:
        无。
    """
    return SqlBackgroundTaskStore(resolve_metadata_db_url())