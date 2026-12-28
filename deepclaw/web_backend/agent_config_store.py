"""在统一元数据数据库中保存全局智能体运行配置。"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

from sqlalchemy import text, update
from sqlmodel import Field, SQLModel, select

from deepclaw.settings import settings
from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    uses_managed_postgres,
)
from deepclaw.web_backend.db import resolve_metadata_db_url


BACKEND_TYPES = frozenset({"local_shell", "store", "opensandbox", "cube_sandbox"})
RUNTIME_MODES = frozenset({"standard", "deep"})


class AgentGlobalConfig(SQLModel, table=True):
    """单行保存全局智能体后端与默认运行模式。"""

    __tablename__ = "agent_global_config"

    id: int = Field(default=1, primary_key=True)
    revision: int = Field(default=1)
    backend_type: str = Field(default="local_shell", max_length=32)
    runtime_mode: str = Field(default="standard", max_length=32)


class AgentGlobalConfigChangedError(Exception):
    """全局智能体配置已被另一个管理员修改。"""


class AgentGlobalConfigStore:
    """读写对所有新智能体会话生效的全局配置。"""

    def __init__(self, db_url: str):
        """创建异步数据库连接。

        Args:
            db_url: 统一元数据数据库连接地址。
        """
        self.db_url = db_url
        self.engine = create_async_engine_from_url(db_url)
        self.sessions = build_async_sessionmaker(self.engine)
        self._initialized = False
        self._lock = asyncio.Lock()

    def _initial_values(self) -> tuple[str, str]:
        """返回首次建表时使用的部署默认值。

        Args:
            无。
        """
        backend_type = settings.BACKEND_TYPE
        runtime_mode = settings.AGENT_RUNTIME_MODE
        if backend_type not in BACKEND_TYPES:
            backend_type = "local_shell"
        if runtime_mode not in RUNTIME_MODES:
            runtime_mode = "standard"
        return backend_type, runtime_mode

    async def initialize(self) -> None:
        """建表并确保存在一条全局配置。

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
                    await session.exec(text("SELECT pg_advisory_xact_lock(1938317043)"))
                if not uses_managed_postgres(self.db_url):
                    await connection.run_sync(
                        AgentGlobalConfig.__table__.create,
                        checkfirst=True,
                    )
                row = (
                    await session.exec(
                        select(AgentGlobalConfig).where(AgentGlobalConfig.id == 1)
                    )
                ).first()
                if row is None:
                    backend_type, runtime_mode = self._initial_values()
                    session.add(
                        AgentGlobalConfig(
                            backend_type=backend_type,
                            runtime_mode=runtime_mode,
                        )
                    )
                await session.commit()
            self._initialized = True

    async def load(self) -> dict[str, Any]:
        """读取全局智能体配置和并发控制版本。

        Args:
            无。
        """
        await self.initialize()
        async with self.sessions() as session:
            row = (
                await session.exec(
                    select(AgentGlobalConfig).where(AgentGlobalConfig.id == 1)
                )
            ).one()
            return {
                "backend_type": row.backend_type,
                "runtime_mode": row.runtime_mode,
                "revision": row.revision,
            }

    async def load_runtime(self) -> tuple[str, str]:
        """读取智能体运行所需的后端类型和默认运行模式。

        Args:
            无。
        """
        state = await self.load()
        return state["backend_type"], state["runtime_mode"]

    async def save(
        self,
        *,
        backend_type: str,
        runtime_mode: str,
        expected_revision: int,
    ) -> dict[str, Any]:
        """按读取版本原子保存全局智能体配置。

        Args:
            backend_type: 新的执行后端类型。
            runtime_mode: 新对话默认使用的运行模式。
            expected_revision: 客户端读取到的版本。

        Raises:
            ValueError: 后端类型或运行模式不受支持。
            AgentGlobalConfigChangedError: 配置已被其他管理员修改。
        """
        if backend_type not in BACKEND_TYPES:
            raise ValueError(f"不支持的 BACKEND_TYPE: {backend_type}")
        if runtime_mode not in RUNTIME_MODES:
            raise ValueError(f"不支持的运行模式: {runtime_mode}")
        await self.initialize()
        async with self.sessions() as session:
            result = await session.exec(
                update(AgentGlobalConfig)
                .where(
                    AgentGlobalConfig.id == 1,
                    AgentGlobalConfig.revision == expected_revision,
                )
                .values(
                    backend_type=backend_type,
                    runtime_mode=runtime_mode,
                    revision=expected_revision + 1,
                )
            )
            if result.rowcount != 1:
                raise AgentGlobalConfigChangedError
            await session.commit()
        return {
            "backend_type": backend_type,
            "runtime_mode": runtime_mode,
            "revision": expected_revision + 1,
        }


@lru_cache(maxsize=1)
def get_agent_config_store() -> AgentGlobalConfigStore:
    """获取当前进程的全局智能体配置存储。

    Args:
        无。
    """
    return AgentGlobalConfigStore(resolve_metadata_db_url())