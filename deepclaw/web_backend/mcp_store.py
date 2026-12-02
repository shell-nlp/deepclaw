"""在统一元数据数据库中保存全局 MCP 配置。"""

import asyncio
from functools import lru_cache
from typing import Any

from sqlalchemy import JSON, text, update
from sqlmodel import Field, SQLModel, select

from deepclaw.settings import settings
from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    uses_managed_postgres,
)
from deepclaw.web_backend.db import resolve_metadata_db_url


class McpGlobalConfig(SQLModel, table=True):
    """单行保存管理员配置的全局 MCP 开关与服务清单。"""

    __tablename__ = "mcp_global_config"

    id: int = Field(default=1, primary_key=True)
    revision: int = Field(default=1)
    enabled: bool = Field(default=False)
    configuration: dict[str, Any] = Field(sa_type=JSON)


class McpGlobalConfigChangedError(Exception):
    """全局 MCP 配置已被另一个管理员修改。"""


class McpGlobalConfigStore:
    """读写面向所有用户生效的 MCP 配置。"""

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

    def _initial_configuration(self) -> dict[str, Any]:
        """从部署级 MCP_CONFIG 生成首次启动值。"""
        configuration = settings.MCP_CONFIG if isinstance(settings.MCP_CONFIG, dict) else {}
        servers = configuration.get("mcpServers")
        if isinstance(servers, dict):
            return {"mcpServers": {name: value for name, value in servers.items() if isinstance(value, dict)}}
        return {"mcpServers": {}}

    async def initialize(self) -> None:
        """建表并确保存在一条全局配置。"""
        async with self._lock:
            if self._initialized:
                return
            async with self.sessions() as session:
                connection = await session.connection()
                if connection.dialect.name == "sqlite":
                    await session.exec(text("BEGIN IMMEDIATE"))
                else:
                    await session.exec(text("SELECT pg_advisory_xact_lock(1938317042)"))
                if not uses_managed_postgres(self.db_url):
                    await connection.run_sync(McpGlobalConfig.__table__.create, checkfirst=True)
                row = (await session.exec(select(McpGlobalConfig).where(McpGlobalConfig.id == 1))).first()
                if row is None:
                    configuration = self._initial_configuration()
                    session.add(McpGlobalConfig(
                        enabled=bool(configuration["mcpServers"]),
                        configuration=configuration,
                    ))
                await session.commit()
            self._initialized = True

    async def load(self) -> dict[str, Any]:
        """读取全局配置和并发控制版本。"""
        await self.initialize()
        async with self.sessions() as session:
            row = (await session.exec(select(McpGlobalConfig).where(McpGlobalConfig.id == 1))).one()
            return {
                "enabled": row.enabled,
                "configuration": row.configuration,
                "revision": row.revision,
            }

    async def load_runtime(self) -> tuple[bool, dict[str, Any]]:
        """读取供智能体运行使用的开关与配置。"""
        state = await self.load()
        return state["enabled"], state["configuration"]

    async def save(
        self,
        *,
        enabled: bool,
        configuration: dict[str, Any],
        expected_revision: int,
    ) -> dict[str, Any]:
        """按读取版本原子保存全局配置。

        Args:
            enabled: 全局 MCP 总开关。
            configuration: 标准 mcpServers 配置。
            expected_revision: 客户端读取到的版本。
        """
        await self.initialize()
        async with self.sessions() as session:
            result = await session.exec(
                update(McpGlobalConfig)
                .where(
                    McpGlobalConfig.id == 1,
                    McpGlobalConfig.revision == expected_revision,
                )
                .values(
                    enabled=enabled,
                    configuration=configuration,
                    revision=expected_revision + 1,
                )
            )
            if result.rowcount != 1:
                raise McpGlobalConfigChangedError
            await session.commit()
        return {
            "enabled": enabled,
            "configuration": configuration,
            "revision": expected_revision + 1,
        }


@lru_cache(maxsize=1)
def get_mcp_config_store() -> McpGlobalConfigStore:
    """获取当前进程的全局 MCP 配置存储。"""
    return McpGlobalConfigStore(resolve_metadata_db_url())
