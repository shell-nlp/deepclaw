"""按类别持久化 JSONL，独立轮转、清理和检索。"""

import asyncio
import re
import sys
from datetime import UTC, datetime, timedelta
from heapq import nlargest
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from pydantic import ValidationError

from deepclaw.web_backend.system_logs.store import LogCategory, LogSearch, LogSearchResult, SystemLog, SystemLogStore

CATEGORIES = ("app", "error", "access", "agent")
LOG_FILENAME = re.compile(r"(?:app|error|access|agent)\.\d{8}T\d{12}\.[0-9a-f]{12}\.log")
MAX_RECORD_BYTES = 64 * 1024
SCAN_BYTES = 128 * 1024 * 1024
SCAN_RECORDS = 200_000


def _newest_lines(stream: BinaryIO):
    """从文件末尾分块读取完整记录，忽略最后一条未写完的记录。

    Args:
        stream: 已打开的日志文件。
    """
    position = stream.seek(0, 2)
    carry = b""
    at_end = True
    while position:
        size = min(position, MAX_RECORD_BYTES)
        position -= size
        stream.seek(position)
        lines = (stream.read(size) + carry).split(b"\n")
        if at_end:
            lines.pop()
            at_end = False
        if not lines:
            return
        carry = lines.pop(0)
        for raw in reversed(lines):
            yield raw
        # 日志行的写入上限和读取块等长，最多跨一个块。
        if len(carry) > MAX_RECORD_BYTES:
            carry = b""
    if carry:
        yield carry


class FileSystemLogStore(SystemLogStore):
    """为每个进程分配独立的文件段，并合并检索挂载目录。"""

    def __init__(self, directory: Path, *, max_bytes: int = 100_000_000, backups: int = 10,
                 retention_days: int = 15):
        """设置日志目录和保留策略。

        Args:
            directory: 挂载的日志目录。
            max_bytes: 单文件最大字节数。
            backups: 每类最多保留的文件数，含当前文件。
            retention_days: 日志保留天数。
        """
        self.directory = directory
        self.max_bytes = max_bytes
        self.backups = backups
        self.retention = timedelta(days=retention_days)
        self.active: dict[LogCategory, tuple[Path, datetime]] = {}
        self.write_lock = asyncio.Lock()
        self.search_slots = asyncio.Semaphore(2)

    async def initialize(self) -> None:
        """创建日志目录，并立即清理过期文件。"""
        await asyncio.to_thread(self.directory.mkdir, parents=True, exist_ok=True, mode=0o750)
        await self.purge()

    async def append(self, records: list[SystemLog]) -> None:
        """在线程中追加一个批次。

        Args:
            records: 当前批次的日志。
        """
        async with self.write_lock:
            await asyncio.to_thread(self._persist, records)

    async def purge(self) -> None:
        """在线程中应用数量限制与保留期。"""
        async with self.write_lock:
            await asyncio.to_thread(self._cleanup)

    def _files(self, category: str) -> list[tuple[float, Path]]:
        """按最后写入时间从新到旧列出本类文件。

        Args:
            category: 文件类别。
        """
        files = []
        for path in self.directory.glob(f"{category}.*.log"):
            if not LOG_FILENAME.fullmatch(path.name) or path.is_symlink():
                continue
            try:
                files.append((path.stat().st_mtime, path))
            except FileNotFoundError:
                continue
        return sorted(files, reverse=True)

    def _cleanup(self) -> None:
        """删除数量超限或已过期的日志文件。"""
        cutoff = (datetime.now(UTC) - self.retention).timestamp()
        for category in CATEGORIES:
            for index, (modified, path) in enumerate(self._files(category)):
                if index >= self.backups or modified <= cutoff:
                    try:
                        path.unlink(missing_ok=True)
                    except PermissionError:
                        # Windows 上其他进程打开文件时等下次清理。
                        continue

    def _persist(self, records: list[SystemLog]) -> None:
        """追加完整 JSON 行并按大小轮转，停用跨保留期的活动文件。

        Args:
            records: 当前批次的日志。
        """
        rotated = False
        now = datetime.now(UTC)
        for record in records:
            category = record.category
            line = record.model_dump_json().encode("utf-8") + b"\n"
            if len(line) > min(MAX_RECORD_BYTES, self.max_bytes):
                line = record.model_copy(update={"details": {"truncated": True}}).model_dump_json().encode("utf-8") + b"\n"
                if len(line) > min(MAX_RECORD_BYTES, self.max_bytes):
                    print("单条系统日志超过大小限制，已丢弃。", file=sys.stderr)
                    continue
            active = self.active.get(category)
            stat = None
            if active is not None and now - active[1] < self.retention:
                try:
                    stat = active[0].stat()
                except FileNotFoundError:
                    pass
            if stat is None or stat.st_size + len(line) > self.max_bytes:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
                path = self.directory / f"{category}.{stamp}.{uuid4().hex[:12]}.log"
                self.active[category] = (path, now)
                rotated = True
            else:
                assert active is not None
                path = active[0]
            # 失败后开启新段，避免追加到可能只有半行的尾部。
            try:
                with path.open("ab") as stream:
                    stream.write(line)
            except OSError as exc:
                self.active.pop(category, None)
                print(f"系统日志写入失败。异常类型 {type(exc).__name__}", file=sys.stderr)
        if rotated:
            self._cleanup()

    async def search(self, query: LogSearch) -> LogSearchResult:
        """在后台检索符合条件的记录。

        Args:
            query: 日志查询条件。
        """
        async with self.search_slots:
            return await asyncio.to_thread(self._search, query)

    def _search(self, query: LogSearch) -> LogSearchResult:
        """扫描候选文件，按时间合并并返回分页及扫描上限状态。

        Args:
            query: 日志查询条件。
        """
        since = max(query.since, datetime.now(UTC) - self.retention)
        keyword = query.keyword.casefold() if query.keyword else None
        trace_bytes = query.trace_id.encode("ascii") if query.trace_id else None
        files = sorted(
            (item for name in ((query.category,) if query.category else CATEGORIES) for item in self._files(name)),
            reverse=True,
        )
        limited = False

        def matching():
            """生成匹配的完整 JSON 行，忽略轮转期间移除的文件。"""
            nonlocal limited
            scanned_bytes = scanned_records = 0
            for modified, path in files:
                if modified < since.timestamp():
                    break
                try:
                    with path.open("rb") as stream:
                        for raw in _newest_lines(stream):
                            scanned_bytes += len(raw) + 1
                            scanned_records += 1
                            if scanned_bytes > SCAN_BYTES or scanned_records > SCAN_RECORDS:
                                limited = True
                                return
                            if trace_bytes and trace_bytes not in raw:
                                continue
                            try:
                                record = SystemLog.model_validate_json(raw)
                            except ValidationError:
                                continue
                            if record.business_module == "other":
                                from deepclaw.web_backend.system_logs.capture import (
                                    business_module_for_logger,
                                    business_module_for_path,
                                )

                                if record.source == "api" and isinstance(record.details.get("route"), str):
                                    record = record.model_copy(update={
                                        "business_module": business_module_for_path(record.details["route"]),
                                    })
                                elif record.source == "backend" and isinstance(record.details.get("module"), str):
                                    record = record.model_copy(update={
                                        "business_module": business_module_for_logger(record.details["module"]),
                                    })
                            if record.created_at.tzinfo is None or record.created_at < since:
                                continue
                            if query.until and record.created_at > query.until:
                                continue
                            if ((query.level and record.level != query.level) or (query.source and record.source != query.source)
                                    or (query.trace_id and record.trace_id != query.trace_id)
                                    or (query.business_module and record.business_module != query.business_module)
                                    or (keyword and keyword not in record.message.casefold())):
                                continue
                            yield record
                except FileNotFoundError:
                    continue

        records = nlargest(query.offset + query.limit, matching(), key=lambda item: (item.created_at, item.id))
        return LogSearchResult(records[query.offset:], limited)
