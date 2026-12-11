"""把进程控制台输出同时写入 console.log，供「原始进程日志」页面查看。"""

import os
import sys
import threading
from pathlib import Path
from typing import TextIO

from loguru import logger

from deepclaw.web_backend.system_logs.process_logs import process_log_directory

def _positive_int(name: str, default: int) -> int:
    """读取正整数环境变量，非法值回退默认。

    Args:
        name: 环境变量名。
        default: 默认值。
    """
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


# 与部署侧的控制台日志保留策略保持一致，可用环境变量覆盖。
MAX_BYTES = _positive_int("PROCESS_LOG_MAX_BYTES", 100 * 1024 * 1024)
BACKUPS = _positive_int("PROCESS_LOG_BACKUPS", 5)
LOG_FORMAT = "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{line} - {message}"


class _ConsoleFileSink:
    """带大小轮转的追加写入器，失败时静默降级。"""

    def __init__(self, path: Path, max_bytes: int = MAX_BYTES, backups: int = BACKUPS):
        """记录目标文件与轮转策略。

        Args:
            path: 当前日志文件路径。
            max_bytes: 单文件大小上限。
            backups: 保留的历史文件数量。
        """
        self.path = path
        self.max_bytes = max_bytes
        self.backups = backups
        self.lock = threading.Lock()
        self.stream: TextIO | None = None
        self.size = 0

    def _open(self) -> None:
        """创建目录并打开追加写入的日志文件。

        Args:
            无。
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open("a", encoding="utf-8", errors="replace")
        self.size = self.path.stat().st_size

    def _rotate(self) -> None:
        """按 console.log → console.1.log → console.N.log 依次轮转。

        Args:
            无。
        """
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        oldest = self.path.with_name(f"console.{self.backups}.log")
        oldest.unlink(missing_ok=True)
        for index in range(self.backups - 1, 0, -1):
            source = self.path.with_name(f"console.{index}.log")
            if source.is_file():
                os.replace(source, self.path.with_name(f"console.{index + 1}.log"))
        if self.path.is_file():
            os.replace(self.path, self.path.with_name("console.1.log"))

    def write(self, text: str) -> None:
        """写一段文本，磁盘异常时只保留终端输出。

        Args:
            text: 待写入的文本。
        """
        if not text:
            return
        size = len(text.encode("utf-8", errors="replace"))
        with self.lock:
            try:
                if self.stream is None:
                    self._open()
                if self.size + size > self.max_bytes:
                    self._rotate()
                    if self.stream is None:
                        self._open()
                assert self.stream is not None
                self.stream.write(text)
                self.stream.flush()
                self.size += size
            except Exception:
                # 磁盘只读、句柄被占用等情况不能影响正常输出。
                self.stream = None

    def flush(self) -> None:
        """刷新底层文件句柄。

        Args:
            无。
        """
        with self.lock:
            if self.stream is not None:
                try:
                    self.stream.flush()
                except Exception:
                    self.stream = None

    def close(self) -> None:
        """关闭底层文件句柄。

        Args:
            无。
        """
        with self.lock:
            if self.stream is not None:
                try:
                    self.stream.close()
                finally:
                    self.stream = None


class _TeeStream:
    """把写入同时转发给原始终端流和日志文件。"""

    def __init__(self, original: TextIO | None, sink: _ConsoleFileSink):
        """绑定原始流与文件写入器。

        Args:
            original: 原始标准流，可能为 None。
            sink: 共用的文件写入器。
        """
        self._original = original
        self._sink = sink

    def write(self, text: str) -> int:
        """先写文件再写终端，保证终端行为不被磁盘问题阻断。

        Args:
            text: 待写入的文本。
        """
        self._sink.write(text)
        if self._original is not None:
            return self._original.write(text)
        return len(text)

    def flush(self) -> None:
        """刷新文件与终端。

        Args:
            无。
        """
        self._sink.flush()
        if self._original is not None:
            self._original.flush()

    def isatty(self) -> bool:
        """沿用原始流的终端判定。

        Args:
            无。
        """
        try:
            return bool(self._original is not None and self._original.isatty())
        except Exception:
            return False

    def writable(self) -> bool:
        """标准流始终可写。

        Args:
            无。
        """
        return True

    def fileno(self) -> int:
        """返回原始流的文件描述符。

        Args:
            无。
        """
        if self._original is None:
            raise OSError("标准流不可用")
        return self._original.fileno()

    @property
    def encoding(self) -> str:
        """返回原始流编码，缺省为 UTF-8。

        Args:
            无。
        """
        return getattr(self._original, "encoding", None) or "utf-8"

    def __getattr__(self, name: str):
        """把其余属性委托给原始流。

        Args:
            name: 属性名。
        """
        original = object.__getattribute__(self, "_original")
        if original is None:
            raise AttributeError(name)
        return getattr(original, name)


def install_console_log() -> None:
    """在进程启动时接管 stdout/stderr 并登记 loguru 文件输出。

    Args:
        无。
    """
    if isinstance(sys.stdout, _TeeStream):
        return
    try:
        sink = _ConsoleFileSink(process_log_directory() / "console.log")
        # 启动时就创建文件，让页面在还没有输出时也能识别到日志存在。
        sink._open()
        if sink.stream is not None:
            sink.stream.close()
        sink.stream = None
    except Exception as exc:
        logger.warning("原始控制台日志不可用，已跳过：{}", exc)
        return

    sys.stdout = _TeeStream(sys.stdout, sink)
    sys.stderr = _TeeStream(sys.stderr, sink)
    logger.add(
        sink.write,
        level="INFO",
        format=LOG_FORMAT,
        backtrace=False,
        diagnose=False,
    )
