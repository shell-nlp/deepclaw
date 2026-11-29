from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import DateTime
from sqlmodel import select
from sqlmodel import Field, SQLModel

from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    create_metadata_tables,
    uses_managed_postgres,
)
from deepclaw.web_backend.db import resolve_metadata_db_url


def _utc_now() -> datetime:
    """返回不带时区的 UTC 当前时间。

    Args:
        无。

    Returns:
        datetime: UTC 当前时间，与既有 SQLite 数据保持同一存储格式。
    """

    return datetime.now(UTC).replace(tzinfo=None)


class CronJob(SQLModel, table=True):
    __tablename__ = "cron_jobs"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    cron_expression: str
    command: str
    description: Optional[str] = None
    enabled: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=_utc_now, sa_type=DateTime)


class CronManager:
    def __init__(self, db_url: Optional[str] = None):
        if db_url is None:
            db_url = resolve_metadata_db_url()

        self.db_url = db_url
        self.engine = create_async_engine_from_url(db_url)
        self.async_session = build_async_sessionmaker(self.engine)
        self._init_done = False

    async def _ensure_init(self):
        if self._init_done:
            return
        if not uses_managed_postgres(self.db_url):
            async with self.engine.begin() as conn:
                await conn.run_sync(create_metadata_tables)
        self._init_done = True

    async def add(
        self,
        name: str,
        cron_expression: str,
        command: str,
        description: Optional[str] = None,
    ) -> CronJob:
        await self._ensure_init()
        async with self.async_session() as session:
            job = CronJob(
                name=name,
                cron_expression=cron_expression,
                command=command,
                description=description,
            )
            session.add(job)
            await session.commit()
            await session.refresh(job)
            return job

    async def list(self, enabled: Optional[bool] = None) -> list[CronJob]:
        await self._ensure_init()
        async with self.async_session() as session:
            statement = select(CronJob)
            if enabled is not None:
                statement = statement.where(CronJob.enabled == enabled)
            statement = statement.order_by(CronJob.created_at.desc())
            result = await session.exec(statement)
            return list(result.all())

    async def get(
        self,
        job_id: Optional[int] = None,
        name: Optional[str] = None,
    ) -> Optional[CronJob]:
        await self._ensure_init()
        async with self.async_session() as session:
            if job_id is not None:
                return await session.get(CronJob, job_id)
            if name:
                result = await session.exec(
                    select(CronJob).where(CronJob.name == name)
                )
                return result.first()
        return None

    async def remove(self, job_id: Optional[int] = None, name: Optional[str] = None) -> bool:
        await self._ensure_init()
        async with self.async_session() as session:
            if job_id is not None:
                job = await session.get(CronJob, job_id)
            elif name:
                result = await session.exec(
                    select(CronJob).where(CronJob.name == name)
                )
                job = result.first()
            else:
                return False

            if job is None:
                return False

            await session.delete(job)
            await session.commit()
            return True

    async def update(
        self,
        job_id: Optional[int] = None,
        name: Optional[str] = None,
        **kwargs,
    ) -> Optional[CronJob]:
        await self._ensure_init()
        async with self.async_session() as session:
            if job_id is not None:
                job = await session.get(CronJob, job_id)
            elif name:
                result = await session.exec(
                    select(CronJob).where(CronJob.name == name)
                )
                job = result.first()
            else:
                return None

            if job is None:
                return None

            for key, value in kwargs.items():
                if hasattr(job, key) and value is not None:
                    setattr(job, key, value)

            job.updated_at = datetime.utcnow()
            session.add(job)
            await session.commit()
            await session.refresh(job)
            return job


_manager: Optional[CronManager] = None


def get_cron_manager(db_url: Optional[str] = None) -> CronManager:
    global _manager
    if _manager is None or db_url is not None:
        _manager = CronManager(db_url)
    return _manager
