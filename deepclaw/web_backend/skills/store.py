"""技能启停偏好的持久化。"""

import asyncio

from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool
from sqlmodel import select

from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    uses_managed_postgres,
)
from deepclaw.web_backend.auth.models import utc_now
from deepclaw.web_backend.db import resolve_metadata_db_url
from deepclaw.web_backend.skills.models import SkillPreference


class SkillPreferenceStore:
    """读写 skill_preferences 表。

    Args:
        db_url: 可选数据库地址，测试时可显式传入。
    """

    def __init__(self, db_url: str | None = None) -> None:
        self.db_url = db_url or resolve_metadata_db_url()
        # SQLite 在测试或多事件循环下使用 NullPool，避免跨事件循环复用连接。
        poolclass = NullPool if self.db_url.startswith("sqlite") else None
        self.engine = create_async_engine_from_url(self.db_url, poolclass=poolclass)
        self.async_session = build_async_sessionmaker(self.engine)
        self._init_done = False
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """仅在非受管 PostgreSQL 环境下自动建表。

        Args:
            无。
        """
        if self._init_done:
            return
        async with self._lock:
            if self._init_done:
                return
            if not uses_managed_postgres(self.db_url):
                async with self.engine.begin() as connection:
                    await connection.run_sync(
                        SkillPreference.__table__.create,
                        checkfirst=True,
                    )
            self._init_done = True

    async def disabled_skills(self, *, user_key: str, scope: str) -> set[str]:
        """读取指定归属与作用域下已停用的技能名。

        Args:
            user_key: 技能归属键，共用技能为空字符串。
            scope: 技能作用域。
        """
        await self.initialize()
        async with self.async_session() as session:
            statement = select(SkillPreference).where(
                SkillPreference.user_key == user_key,
                SkillPreference.scope == scope,
                SkillPreference.enabled.is_(False),
            )
            return {
                record.skill_name
                for record in (await session.exec(statement)).all()
            }

    async def set_enabled(
        self,
        *,
        user_key: str,
        scope: str,
        skill_name: str,
        enabled: bool,
    ) -> None:
        """写入技能启停状态，冲突时重试一次覆盖并发创建。

        Args:
            user_key: 技能归属键，共用技能为空字符串。
            scope: 技能作用域。
            skill_name: 技能目录名称。
            enabled: 是否启用。
        """
        await self.initialize()
        for attempt in range(2):
            async with self.async_session() as session:
                statement = select(SkillPreference).where(
                    SkillPreference.user_key == user_key,
                    SkillPreference.scope == scope,
                    SkillPreference.skill_name == skill_name,
                )
                record = (await session.exec(statement)).first()
                if record is None:
                    if enabled:
                        return
                    record = SkillPreference(
                        user_key=user_key,
                        scope=scope,
                        skill_name=skill_name,
                        enabled=False,
                        updated_at=utc_now(),
                    )
                else:
                    record.enabled = enabled
                    record.updated_at = utc_now()
                session.add(record)
                try:
                    await session.commit()
                    return
                except IntegrityError:
                    await session.rollback()
                    if attempt:
                        raise

    async def remove(self, *, user_key: str, scope: str, skill_name: str) -> None:
        """删除指定技能的偏好记录。

        Args:
            user_key: 技能归属键，共用技能为空字符串。
            scope: 技能作用域。
            skill_name: 技能目录名称。
        """
        await self.initialize()
        async with self.async_session() as session:
            statement = select(SkillPreference).where(
                SkillPreference.user_key == user_key,
                SkillPreference.scope == scope,
                SkillPreference.skill_name == skill_name,
            )
            record = (await session.exec(statement)).first()
            if record is None:
                return
            await session.delete(record)
            await session.commit()

    async def close(self) -> None:
        """释放连接池。

        Args:
            无。
        """
        await self.engine.dispose()
