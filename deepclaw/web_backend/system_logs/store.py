"""系统日志记录与存储契约。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

LOG_PATH = "/api/system/logs"
LogCategory = Literal["app", "error", "access", "agent"]
BUSINESS_MODULES = (
    "chat", "files", "schedules", "mcp", "agent_config", "models", "system",
    "channels", "devices", "frontend", "other",
)
BusinessModule = Literal[
    "chat", "files", "schedules", "mcp", "agent_config", "models", "system",
    "channels", "devices", "frontend", "other",
]


class SystemLog(BaseModel):
    """保存已脱敏的运行记录。"""

    id: str = Field(default_factory=lambda: uuid4().hex)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    trace_id: str | None = None
    level: str
    source: str
    message: str
    details: dict
    category: LogCategory
    business_module: BusinessModule = "other"


@dataclass(frozen=True)
class LogSearch:
    """描述可移植的日志过滤和分页条件。"""

    since: datetime
    until: datetime | None = None
    level: str | None = None
    source: str | None = None
    trace_id: str | None = None
    keyword: str | None = None
    offset: int = 0
    limit: int = 40
    category: LogCategory | None = None
    business_module: BusinessModule | None = None


@dataclass
class LogSearchResult:
    """日志分页结果和扫描上限标记。"""

    records: list[SystemLog]
    scan_limited: bool = False


class SystemLogStore(ABC):
    """定义日志存储和保留策略的操作。"""

    @abstractmethod
    async def initialize(self) -> None:
        """初始化存储。"""

    @abstractmethod
    async def append(self, records: list[SystemLog]) -> None:
        """批量保存日志。

        Args:
            records: 待保存的脱敏记录。
        """

    @abstractmethod
    async def search(self, query: LogSearch) -> LogSearchResult:
        """按时间和过滤条件查询日志。

        Args:
            query: 查询条件与分页范围。
        """

    @abstractmethod
    async def purge(self) -> None:
        """清理超过保留限制的日志。"""
