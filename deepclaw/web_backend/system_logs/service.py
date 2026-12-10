"""日志队列及存储适配器装配。"""

import asyncio
import sys
from pathlib import Path

from deepclaw.constant import HOME_PATH
from deepclaw.settings import settings
from deepclaw.web_backend.system_logs.file_store import FileSystemLogStore
from deepclaw.web_backend.system_logs.store import LogSearch, LogSearchResult, SystemLog, SystemLogStore


def _create_file_store() -> SystemLogStore:
    """根据部署配置创建文件适配器。"""
    directory = Path(settings.SYSTEM_LOG_DIR) if settings.SYSTEM_LOG_DIR else HOME_PATH / "logs" / "backend"
    return FileSystemLogStore(directory, retention_days=settings.SYSTEM_LOG_RETENTION_DAYS)


STORE_FACTORIES = {"file": _create_file_store}


def create_system_log_service() -> "SystemLogService":
    """按配置装配日志采集服务与存储适配器。"""
    return SystemLogService(STORE_FACTORIES[settings.SYSTEM_LOG_BACKEND]())


class SystemLogService:
    """用有界队列解耦业务请求与存储。"""

    def __init__(self, store: SystemLogStore):
        """绑定存储与有界队列。

        Args:
            store: 日志存储适配器。
        """
        self.store = store
        self.queue: asyncio.Queue[SystemLog] = asyncio.Queue(maxsize=1024)
        self.dropped = 0
        self.stop = asyncio.Event()

    def submit(self, record: SystemLog) -> None:
        """把脱敏记录加入待写队列。

        Args:
            record: 待保存的日志。
        """
        try:
            self.queue.put_nowait(record)
        except asyncio.QueueFull:
            self.dropped += 1

    async def search(self, query: LogSearch) -> LogSearchResult:
        """查询存储中的日志。

        Args:
            query: 日志查询条件。
        """
        return await self.store.search(query)

    async def write_batch(self) -> None:
        """尝试批量保存当前队列中的记录。"""
        records = []
        while not self.queue.empty() and len(records) < 100:
            records.append(self.queue.get_nowait())
        if records:
            try:
                await self.store.append(records)
            except Exception as exc:
                print(f"系统日志写入失败。异常类型 {type(exc).__name__}", file=sys.stderr)
        if self.dropped:
            print(f"系统日志队列已满，丢弃 {self.dropped} 条。", file=sys.stderr)
            self.dropped = 0

    async def run(self) -> None:
        """定时保存日志，并独立执行每小时的保留清理。"""
        loop = asyncio.get_running_loop()
        next_cleanup = loop.time() + 3600
        while not self.stop.is_set() or not self.queue.empty():
            await self.write_batch()
            if loop.time() >= next_cleanup:
                next_cleanup = loop.time() + 3600
                try:
                    await self.store.purge()
                except Exception as exc:
                    print(f"系统日志清理失败。异常类型 {type(exc).__name__}", file=sys.stderr)
            if not self.stop.is_set():
                try:
                    await asyncio.wait_for(self.stop.wait(), timeout=0.25)
                except TimeoutError:
                    pass
