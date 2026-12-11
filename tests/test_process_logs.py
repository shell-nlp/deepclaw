"""原始进程日志的有界读取与游标分页测试。"""

from pathlib import Path

from deepclaw.settings import settings
from deepclaw.web_backend.system_logs.console_log import _ConsoleFileSink
from deepclaw.web_backend.system_logs.process_logs import (
    available_process_log_segments,
    read_process_log_after,
    read_process_log_tail,
)


def _write_console(path: Path, count: int) -> None:
    """写入带标识的控制台测试日志。

    Args:
        path: 控制台日志路径。
        count: 写入行数。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"line-{index:04d}\n" for index in range(count)), encoding="utf-8")


def test_process_log_tail_and_before_use_byte_cursors(tmp_path, monkeypatch):
    """校验尾部窗口和向前分页不会读取整个文件。

    Args:
        tmp_path: 临时日志目录。
        monkeypatch: 测试配置覆盖工具。
    """
    monkeypatch.setattr(settings, "SYSTEM_LOG_DIR", str(tmp_path))
    path = tmp_path / "console.log"
    _write_console(path, 1000)

    latest = read_process_log_tail(100)
    assert latest is not None
    assert [line.text for line in latest.lines[-3:]] == ["line-0997", "line-0998", "line-0999"]
    assert latest.has_more is True
    assert latest.next_before is not None

    older = read_process_log_tail(100, before=latest.next_before)
    assert older is not None
    assert older.lines[-1].text == "line-0899"


def test_process_log_after_and_rotated_segments(tmp_path, monkeypatch):
    """校验增量游标和轮转段访问。

    Args:
        tmp_path: 临时日志目录。
        monkeypatch: 测试配置覆盖工具。
    """
    monkeypatch.setattr(settings, "SYSTEM_LOG_DIR", str(tmp_path))
    path = tmp_path / "console.log"
    _write_console(path, 3)
    start = path.stat().st_size
    with path.open("a", encoding="utf-8") as stream:
        stream.write("line-0003\nline-0004\n")
    (tmp_path / "console.1.log").write_text("rotated\n", encoding="utf-8")

    page = read_process_log_after(start, 100)
    assert page is not None
    assert [line.text for line in page.lines] == ["line-0003", "line-0004"]
    segments = available_process_log_segments()
    assert {segment for segment, *_ in segments} == {"current", "1"}


def test_process_log_tail_strips_ansi_codes(tmp_path, monkeypatch):
    """校验终端颜色控制码不会出现在页面文本里。

    Args:
        tmp_path: 临时日志目录。
        monkeypatch: 测试配置覆盖工具。
    """
    monkeypatch.setattr(settings, "SYSTEM_LOG_DIR", str(tmp_path))
    (tmp_path / "console.log").write_bytes(b"\x1b[32mINFO:\x1b[0m hello\n")

    page = read_process_log_tail(50)
    assert page is not None
    assert page.lines[-1].text == "INFO: hello"


def test_console_log_rotates_by_size(tmp_path):
    """校验进程控制台日志按大小轮转并保留配置数量。

    Args:
        tmp_path: 临时日志目录。
    """
    sink = _ConsoleFileSink(tmp_path / "console.log", max_bytes=32, backups=2)
    sink.write("first-entry\n")
    sink.write("second-entry\n")
    sink.write("third-entry\n")
    sink.close()

    assert (tmp_path / "console.log").is_file()
    assert (tmp_path / "console.1.log").is_file()
    assert not (tmp_path / "console.2.log").exists()
