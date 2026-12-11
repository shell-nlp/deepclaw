"""按窗口和字节游标读取容器内进程控制台日志。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from deepclaw.constant import HOME_PATH
from deepclaw.settings import settings

READ_WINDOW_BYTES = 2 * 1024 * 1024
MAX_LINE_BYTES = 64 * 1024
# 终端彩色输出会把 ANSI 转义码一并写入文件，浏览器无法解析，读取时统一剥除。
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


@dataclass(frozen=True)
class ProcessLogLine:
    """一条原始控制台日志。"""

    offset: int
    end_offset: int
    text: str


@dataclass(frozen=True)
class ProcessLogPage:
    """原始日志分页结果。"""

    segment: str
    file_size: int
    modified_at: datetime | None
    lines: list[ProcessLogLine]
    next_before: int | None = None
    next_after: int | None = None
    has_more: bool = False
    reset: bool = False


def process_log_directory() -> Path:
    """返回进程控制台日志目录。

    Args:
        无。
    """
    return Path(settings.SYSTEM_LOG_DIR) if settings.SYSTEM_LOG_DIR else HOME_PATH / "logs" / "backend"


def process_log_path(segment: str = "current") -> Path | None:
    """解析允许访问的控制台日志段。

    Args:
        segment: current 或正整数轮转序号。
    """
    if segment == "current":
        path = process_log_directory() / "console.log"
    elif segment.isdigit() and int(segment) >= 1:
        path = process_log_directory() / f"console.{int(segment)}.log"
    else:
        return None
    return path if path.is_file() and not path.is_symlink() else None


def available_process_log_segments() -> list[tuple[str, Path, int, datetime]]:
    """列出当前及轮转控制台日志。

    Args:
        无。
    """
    directory = process_log_directory()
    paths: list[tuple[str, Path]] = []
    current = directory / "console.log"
    if current.is_file() and not current.is_symlink():
        paths.append(("current", current))
    for path in directory.glob("console.*.log"):
        suffix = path.name.removeprefix("console.").removesuffix(".log")
        if suffix.isdigit() and int(suffix) >= 1 and path.is_file() and not path.is_symlink():
            paths.append((str(int(suffix)), path))
    result = []
    for segment, path in paths:
        stat = path.stat()
        result.append((segment, path, stat.st_size, datetime.fromtimestamp(stat.st_mtime, UTC)))
    return result


def _line_entries(data: bytes, start_offset: int) -> list[ProcessLogLine]:
    """把字节窗口拆成带偏移量的完整行。

    Args:
        data: 待解析的字节窗口。
        start_offset: 窗口首字节在文件中的偏移。
    """
    entries: list[ProcessLogLine] = []
    offset = start_offset
    for raw in data.splitlines(keepends=True):
        current = offset
        offset += len(raw)
        if not raw.endswith((b"\n", b"\r")):
            continue
        text = raw.rstrip(b"\r\n")
        if len(text) > MAX_LINE_BYTES:
            text = text[:MAX_LINE_BYTES] + b"...[truncated]"
        entries.append(ProcessLogLine(current, offset, ANSI_ESCAPE.sub("", text.decode("utf-8", errors="replace"))))
    return entries


def read_process_log_tail(limit: int, before: int | None = None, keyword: str | None = None,
                          segment: str = "current") -> ProcessLogPage | None:
    """从文件尾部或指定偏移向前读取有界窗口。

    Args:
        limit: 最多返回行数。
        before: 向前分页的起始字节偏移。
        keyword: 可选关键词过滤。
        segment: 日志轮转段。
    """
    path = process_log_path(segment)
    if path is None:
        return None
    stat = path.stat()
    size = stat.st_size
    end = min(max(before if before is not None else size, 0), size)
    start = max(0, end - READ_WINDOW_BYTES)
    with path.open("rb") as stream:
        stream.seek(start)
        data = stream.read(end - start)
    if start:
        newline = data.find(b"\n")
        if newline < 0:
            data = b""
            start = end
        else:
            data = data[newline + 1:]
            start += newline + 1
    entries = _line_entries(data, start)
    needle = keyword.casefold() if keyword else None
    if needle:
        entries = [entry for entry in entries if needle in entry.text.casefold()]
    selected = entries[-limit:]
    has_more = start > 0 or len(entries) > limit
    return ProcessLogPage(
        segment=segment,
        file_size=size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, UTC),
        lines=selected,
        next_before=selected[0].offset if selected and has_more else (start if has_more else None),
        next_after=size,
        has_more=has_more,
    )


def read_process_log_after(after: int, limit: int, keyword: str | None = None,
                           segment: str = "current") -> ProcessLogPage | None:
    """读取指定游标之后的新增日志。

    Args:
        after: 上次读取结束位置的字节偏移。
        limit: 最多返回行数。
        keyword: 可选关键词过滤。
        segment: 日志轮转段。
    """
    path = process_log_path(segment)
    if path is None:
        return None
    stat = path.stat()
    size = stat.st_size
    reset = after < 0 or after > size
    start = 0 if reset else after
    end = min(size, start + READ_WINDOW_BYTES)
    with path.open("rb") as stream:
        stream.seek(start)
        data = stream.read(end - start)
    entries = _line_entries(data, start)
    needle = keyword.casefold() if keyword else None
    matched = [entry for entry in entries if not needle or needle in entry.text.casefold()]
    visible = matched[:limit]
    consumed = visible[-1].end_offset if visible else (entries[-1].end_offset if entries else end)
    consumed = min(consumed, end)
    return ProcessLogPage(
        segment=segment,
        file_size=size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, UTC),
        lines=visible,
        next_before=None,
        next_after=consumed,
        has_more=consumed < size,
        reset=reset,
    )
