"""DeepClaw 本地 Shell 后端编码修复测试。"""

from __future__ import annotations

import locale
import sys
from pathlib import Path

import pytest

from deepclaw.sandbox.local_shell import (
    DeepClawLocalShellBackend,
    _decode_console_output,
)


def test_decode_console_output_keeps_valid_utf8() -> None:
    """合法 UTF-8 输出保持原样。

    Args:
        无。
    """
    assert _decode_console_output("正常中文输出") == "正常中文输出"


def test_decode_console_output_falls_back_to_gbk() -> None:
    """非法 UTF-8 的 GBK 字节回退到 GBK 解码。

    Args:
        无。
    """
    raw = "错误: 不支持输入重新定向，立即退出此进程。".encode("gbk")
    text = raw.decode("utf-8", errors="surrogateescape")
    assert "\ufffd" not in text
    assert _decode_console_output(text, encodings=("gbk",)) == (
        "错误: 不支持输入重新定向，立即退出此进程。"
    )


def test_decode_console_output_keeps_mixed_ascii_prefix() -> None:
    """GBK 与 ASCII 混排时按 GBK 完整还原前缀和中文。

    Args:
        无。
    """
    raw = "[stderr] 错误: 测试".encode("gbk")
    text = raw.decode("utf-8", errors="surrogateescape")
    assert _decode_console_output(text, encodings=("gbk",)) == "[stderr] 错误: 测试"


@pytest.mark.skipif(
    sys.platform != "win32" or locale.getencoding().lower() not in {"cp936", "gbk"},
    reason="仅在中文 Windows 控制台代码页下验证真实子进程输出",
)
def test_backend_decodes_real_gbk_console_output(tmp_path: Path) -> None:
    """真实子进程写出 GBK 字节时后端不再产生乱码。

    Args:
        tmp_path: pytest 临时目录。
    """
    script = tmp_path / "emit_gbk.py"
    script.write_text(
        "import sys\n"
        "sys.stderr.buffer.write('错误: 中文输出'.encode('gbk'))\n",
        encoding="utf-8",
    )
    backend = DeepClawLocalShellBackend(
        root_dir=tmp_path,
        virtual_mode=False,
        inherit_env=True,
    )
    response = backend.execute(f'"{sys.executable}" "{script}"')
    assert "错误: 中文输出" in response.output
    assert "\ufffd" not in response.output

@pytest.mark.skipif(sys.platform != "win32", reason="仅在 Windows 验证 cmd Python 别名")
def test_backend_exposes_windows_python_aliases(tmp_path: Path) -> None:
    """验证 Windows local_shell 中的 python 与 python3 均指向当前项目解释器。

    Args:
        tmp_path: pytest 临时目录。
    """
    backend = DeepClawLocalShellBackend(
        root_dir=tmp_path,
        virtual_mode=False,
        inherit_env=True,
    )
    expected = Path(sys.executable).resolve()

    for command in (
        'python -c "import sys; print(sys.executable)"',
        'python3 -c "import sys; print(sys.executable)"',
    ):
        response = backend.execute(command, timeout=30)
        assert response.exit_code == 0
        assert Path(response.output.strip()).resolve() == expected

    alias_dir = tmp_path / ".skill_runtime" / "bin"
    assert (alias_dir / "python.cmd").is_file()
    assert (alias_dir / "python3.cmd").is_file()