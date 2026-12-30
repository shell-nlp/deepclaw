"""DeepClaw 本地 Shell 执行后端。

DeepAgents 的 ``LocalShellBackend`` 使用 ``subprocess.Popen(text=True)`` 的默认文本
编码读取子进程输出。Windows 上如果进程运行在 Python UTF-8 模式（``PYTHONUTF8=1``
或 ``-X utf8``），默认编码会变成 UTF-8，而 ``cmd.exe`` 与系统命令仍按控制台代码页
（中文环境为 GBK/CP936）写出字节，导致中文输出乱码。

这里复用父类的进程管理与超时逻辑，只把输出改为 ``utf-8 + surrogateescape`` 读入：
出现非法 UTF-8 字节时再回退到 Windows OEM/ANSI 代码页解码，保证 UTF-8 模式与默认
模式下都能正确显示中文。
"""

from __future__ import annotations

import locale
import os
import subprocess
import sys
import threading
from pathlib import Path

from deepagents.backends.local_shell import (
    LocalShellBackend,
    _CommandTimeout,
    _communicate,
)
from deepagents.backends.protocol import ExecuteResponse
from loguru import logger

_IS_WINDOWS = sys.platform == "win32"


def _decode_console_output(
    text: str,
    *,
    encodings: tuple[str, ...] | None = None,
) -> str:
    """把含 surrogateescape 字节的输出回退到 Windows 控制台代码页解码。

    Args:
        text: 以 ``utf-8 + surrogateescape`` 读取到的子进程输出。
        encodings: 可选的候选解码编码；省略时使用 Windows OEM/ANSI 或系统 locale 编码。
    """
    if not text or not any("\udc80" <= char <= "\udcff" for char in text):
        return text
    raw = text.encode("utf-8", errors="surrogateescape")
    candidates: list[str] = list(encodings or ())
    if not candidates:
        if _IS_WINDOWS:
            candidates.extend(["oem", "mbcs"])
        candidates.append(locale.getencoding() or "utf-8")
    for encoding in dict.fromkeys(candidates):
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


class DeepClawLocalShellBackend(LocalShellBackend):
    """修复 Windows 控制台中文输出乱码的本地 Shell 后端。"""

    def _prepare_windows_python_aliases(self) -> None:
        """在 Windows 本地 Shell 中提供稳定的 python 与 python3 命令。

        Args:
            无。

        Returns:
            无。
        """
        if getattr(self, "_python_aliases_ready", False):
            return
        self._python_aliases_ready = True
        if not _IS_WINDOWS:
            return
        python_executable = Path(sys.executable)
        if not python_executable.is_file():
            return
        try:
            alias_dir = Path(self.cwd) / ".skill_runtime" / "bin"
            alias_dir.mkdir(parents=True, exist_ok=True)
            python_path = str(python_executable).replace("%", "%%")
            script = f'@echo off\r\n"{python_path}" %*\r\n'.encode("utf-8")
            for filename in ("python.cmd", "python3.cmd"):
                alias_path = alias_dir / filename
                if not alias_path.exists() or alias_path.read_bytes() != script:
                    alias_path.write_bytes(script)
            path_value = self._env.get("PATH", "")
            path_entries = [entry for entry in path_value.split(os.pathsep) if entry]
            alias_value = str(alias_dir)
            first_entry = path_entries[0].strip('"') if path_entries else ""
            if not first_entry or Path(first_entry).resolve() != alias_dir.resolve():
                path_entries = [alias_value, *[entry for entry in path_entries if entry != alias_value]]
            self._env["PATH"] = os.pathsep.join(path_entries)
            pathext = self._env.get("PATHEXT") or os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD"
            if ".cmd" not in pathext.lower():
                pathext = f"{pathext};.CMD"
            self._env["PATHEXT"] = pathext
        except OSError as exc:
            logger.warning("准备 Windows Python 命令别名失败: {}", type(exc).__name__)

    def _execute(
        self,
        command: str,
        *,
        timeout: int | None,
        cancellation_event: threading.Event | None = None,
    ) -> ExecuteResponse:
        """执行 shell 命令，并回退解码非 UTF-8 的 Windows 控制台输出。

        Args:
            command: 要执行的完整 shell 命令。
            timeout: 命令超时秒数；省略时使用后端默认超时。
            cancellation_event: 异步取消时由外层设置的取消事件。
        """
        if not command or not isinstance(command, str):
            return ExecuteResponse(
                output="Error: Command must be a non-empty string.",
                exit_code=1,
                truncated=False,
            )

        effective_timeout = timeout if timeout is not None else self._default_timeout
        if effective_timeout <= 0:
            msg = f"timeout must be positive, got {effective_timeout}"
            raise ValueError(msg)

        self._prepare_windows_python_aliases()
        try:
            start_new_session = not _IS_WINDOWS
            process = subprocess.Popen(  # noqa: S602
                command,
                shell=True,  # Intentional: designed for LLM-controlled shell execution
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,  # Prevent hanging on commands that read stdin (e.g. python, cat)
                text=True,
                encoding="utf-8",
                errors="surrogateescape",
                env=self._env,
                cwd=str(self.cwd),  # Use the root_dir from FilesystemBackend
                start_new_session=start_new_session,
            )
            # `start_new_session` runs `setsid()`, which makes the child a
            # session and group leader, so its process group id equals its pid.
            process_group = process.pid if start_new_session else None
            stdout, stderr = _communicate(
                process,
                effective_timeout,
                cancellation_event,
                process_group=process_group,
            )
            output, truncated = self._combine_output(
                _decode_console_output(stdout),
                _decode_console_output(stderr),
            )

            if process.returncode != 0:
                output = f"{output.rstrip()}\n\nExit code: {process.returncode}"

            return ExecuteResponse(
                output=output,
                exit_code=process.returncode,
                truncated=truncated,
            )

        except _CommandTimeout as error:
            if timeout is not None:
                msg = f"Error: Command timed out after {effective_timeout} seconds (custom timeout). The command may be stuck or require more time."
            else:
                msg = f"Error: Command timed out after {effective_timeout} seconds. For long-running commands, re-run using the timeout parameter."
            truncated = False
            if error.output or error.stderr:
                partial, truncated = self._combine_output(
                    _decode_console_output(error.output),
                    _decode_console_output(error.stderr),
                )
                msg = f"{msg}\n\nOutput before the timeout:\n{partial}"
            if not error.terminated:
                msg = f"{msg}\n\nWarning: the command could not be stopped and may still be running. Re-running it may start a second copy."
            elif _IS_WINDOWS:
                msg = f"{msg}\n\nNote: the shell was stopped, but processes it started may still be running."
            return ExecuteResponse(
                output=msg,
                exit_code=124,  # Standard timeout exit code
                truncated=truncated,
            )
        except Exception as e:  # noqa: BLE001  # Preserve error responses without logging sensitive exception details.
            logger.error(
                "Local shell command failed on backend {}: {}",
                self.id,
                type(e).__name__,
            )
            return ExecuteResponse(
                output=f"Error executing command ({type(e).__name__}): {e}",
                exit_code=1,
                truncated=False,
            )