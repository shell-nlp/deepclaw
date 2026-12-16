"""CubeSandbox 执行后端。

CubeSandbox 提供 E2B 兼容 API，本模块复用官方 e2b SDK 完成沙箱生命周期、
命令执行和文件读写。每个用户使用独立沙箱与独立 volume，避免跨用户文件泄漏。
"""

from __future__ import annotations

from deepagents.backends.sandbox import (
    BaseSandbox,
    ExecuteResponse,
    FileDownloadResponse,
    FileUploadResponse,
    WriteResult,
)
from e2b import Sandbox as E2BSandbox
from e2b import Volume
from langgraph.runtime import get_runtime
from loguru import logger

from deepclaw.constant import WORKSPACE_PATH
from deepclaw.sandbox.naming import build_sandbox_volume_name
from deepclaw.settings import settings

_USER_WORKSPACE = "/.deepclaw"
_CONVERSATION_HISTORY = "/conversation_history"
_SHARED_WORKSPACE = "/shared_workspace"

# 公共技能按用户复制到各自沙箱内；超过该大小则跳过，避免创建沙箱过慢。
_SHARED_SYNC_MAX_BYTES = 50 * 1024 * 1024


class CubeSandbox(BaseSandbox):
    """基于 CubeSandbox（E2B 兼容 API）的 DeepAgents 执行后端。"""

    def __init__(self, command_timeout: int | None = None):
        """初始化后端。

        Args:
            command_timeout: 单条命令默认超时秒数；为空时读取配置。
        """
        self.command_timeout = (
            command_timeout or settings.CUBE_SANDBOX_COMMAND_TIMEOUT_SECONDS
        )
        self._volume_cache: dict[str, Volume] = {}

    @staticmethod
    def _api_opts() -> dict[str, str]:
        """返回 e2b SDK 的连接参数。"""
        return {
            "api_url": settings.CUBE_SANDBOX_API_URL,
            "api_key": settings.CUBE_SANDBOX_API_KEY,
        }

    def _get_or_create_volume(self, name: str) -> Volume:
        """按名称获取 volume，不存在时创建。

        Args:
            name: volume 名称。

        Returns:
            Volume: 可挂载到沙箱的 volume 实例。
        """
        cached = self._volume_cache.get(name)
        if cached is not None:
            return cached

        opts = self._api_opts()
        for info in Volume.list(**opts):
            if info.name == name:
                volume = Volume.connect(info.volume_id, **opts)
                self._volume_cache[name] = volume
                return volume

        try:
            volume = Volume.create(name, **opts)
        except Exception:
            # 多进程并发创建同名 volume 时，重新查询一次再决定是否抛出。
            for info in Volume.list(**opts):
                if info.name == name:
                    volume = Volume.connect(info.volume_id, **opts)
                    self._volume_cache[name] = volume
                    return volume
            raise

        self._volume_cache[name] = volume
        return volume

    def create_sandbox(self, user_id: str) -> E2BSandbox:
        """为用户创建独立沙箱。

        Args:
            user_id: 用户标识，用于生成独立 volume。

        Returns:
            E2BSandbox: 已就绪的沙箱实例。
        """
        volume_mounts = None
        if settings.CUBE_SANDBOX_USE_VOLUMES:
            volume_mounts = {
                _USER_WORKSPACE: self._get_or_create_volume(
                    build_sandbox_volume_name("deepclaw", user_id)
                ),
                _CONVERSATION_HISTORY: self._get_or_create_volume(
                    build_sandbox_volume_name(
                        "deepclaw-conversation-history", user_id
                    )
                ),
            }

        sandbox = E2BSandbox.create(
            template=settings.CUBE_SANDBOX_TEMPLATE,
            timeout=settings.CUBE_SANDBOX_TIMEOUT_SECONDS,
            metadata={"user_id": user_id},
            volume_mounts=volume_mounts,
            **self._api_opts(),
        )
        try:
            self._bootstrap_sandbox(sandbox)
        except Exception as exc:
            logger.warning(f"CubeSandbox 初始化工作目录失败({exc})，继续使用沙箱")
        return sandbox

    def _bootstrap_sandbox(self, sandbox: E2BSandbox) -> None:
        """创建用户目录并同步公共技能。

        Args:
            sandbox: 新建的沙箱实例。
        """
        sandbox.commands.run(
            f"mkdir -p {_USER_WORKSPACE}/workspace/skills "
            f"{_CONVERSATION_HISTORY} {_SHARED_WORKSPACE}",
            timeout=self.command_timeout,
        )
        self._sync_shared_workspace(sandbox)

    def _sync_shared_workspace(self, sandbox: E2BSandbox) -> None:
        """把公共技能和 AGENTS.md 复制到当前用户的沙箱内。

        这是按用户复制，不是跨用户共享挂载，因此不会破坏用户文件隔离。

        Args:
            sandbox: 目标沙箱实例。
        """
        if not WORKSPACE_PATH.is_dir():
            return

        entries: list[dict[str, object]] = []
        total_bytes = 0
        for candidate in (WORKSPACE_PATH / "skills", WORKSPACE_PATH / "AGENTS.md"):
            if not candidate.exists():
                continue
            files = (
                [candidate]
                if candidate.is_file()
                else [path for path in candidate.rglob("*") if path.is_file()]
            )
            for path in files:
                data = path.read_bytes()
                total_bytes += len(data)
                if total_bytes > _SHARED_SYNC_MAX_BYTES:
                    logger.warning(
                        f"公共工作区超过 {_SHARED_SYNC_MAX_BYTES} 字节，跳过同步"
                    )
                    return
                relative = path.relative_to(WORKSPACE_PATH).as_posix()
                entries.append(
                    {"path": f"{_SHARED_WORKSPACE}/{relative}", "data": data}
                )

        if entries:
            sandbox.files.write_files(entries)

    def connect_sandbox(self, sandbox_id: str) -> E2BSandbox:
        """连接已有沙箱。

        Args:
            sandbox_id: 沙箱 ID。

        Returns:
            E2BSandbox: 已连接的沙箱实例。
        """
        return E2BSandbox.connect(
            sandbox_id,
            timeout=settings.CUBE_SANDBOX_TIMEOUT_SECONDS,
            **self._api_opts(),
        )

    def get_sandbox(self) -> E2BSandbox:
        """获取当前用户的沙箱，没有则创建。"""
        runtime = get_runtime()
        user_id = (getattr(runtime, "state", {}) or {}).get("user_id", "default")
        store_key = (f"user_{user_id}",)
        store_item = runtime.store.get(store_key, "cube_sandbox_id")
        if store_item:
            sandbox_id = store_item.value["sandbox_id"]
            logger.debug(f"得到用户 {user_id} 已存在的 CubeSandbox ID: {sandbox_id}")
            try:
                sandbox = self.connect_sandbox(sandbox_id)
                sandbox.set_timeout(settings.CUBE_SANDBOX_TIMEOUT_SECONDS)
                return sandbox
            except Exception as exc:
                logger.warning(
                    f"连接已有 CubeSandbox 失败({exc})，将为用户 {user_id} 创建新沙箱"
                )
                runtime.store.delete(store_key, "cube_sandbox_id")

        sandbox = self.create_sandbox(user_id)
        runtime.store.put(
            store_key,
            "cube_sandbox_id",
            {"sandbox_id": sandbox.sandbox_id},
        )
        logger.debug(f"为用户 {user_id} 创建新 CubeSandbox，ID 为 {sandbox.sandbox_id}")
        return sandbox

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        """在沙箱内执行 shell 命令。"""
        sandbox = self.get_sandbox()
        try:
            result = sandbox.commands.run(
                command,
                timeout=timeout or self.command_timeout,
            )
            output = result.stdout or ""
            if result.stderr:
                output = f"{output}\n[stderr]\n{result.stderr}" if output else result.stderr
            return ExecuteResponse(
                output=output,
                exit_code=result.exit_code,
                truncated=False,
            )
        except Exception as exc:
            return ExecuteResponse(output=str(exc), exit_code=1, truncated=False)

    def write(self, file_path: str, content: str) -> WriteResult:
        """写入单个文件。"""
        sandbox = self.get_sandbox()
        sandbox.files.write(file_path, content)
        return WriteResult(path=file_path)

    def upload_files(self, files: list[tuple[str, bytes]]) -> list[FileUploadResponse]:
        """批量上传文件。"""
        sandbox = self.get_sandbox()
        entries = [{"path": path, "data": content} for path, content in files]
        try:
            sandbox.files.write_files(entries)
            return [
                FileUploadResponse(path=path, error=None) for path, _ in files
            ]
        except Exception:
            responses: list[FileUploadResponse] = []
            for path, content in files:
                try:
                    sandbox.files.write(path, content)
                    responses.append(FileUploadResponse(path=path, error=None))
                except Exception:
                    responses.append(
                        FileUploadResponse(path=path, error="unknown_error")
                    )
            return responses

    def download_files(self, paths: list[str]) -> list[FileDownloadResponse]:
        """批量下载文件。"""
        sandbox = self.get_sandbox()
        responses: list[FileDownloadResponse] = []
        for path in paths:
            try:
                content = sandbox.files.read(path, format="bytes")
                responses.append(
                    FileDownloadResponse(
                        path=path,
                        content=bytes(content),
                        error=None,
                    )
                )
            except Exception:
                responses.append(
                    FileDownloadResponse(
                        path=path,
                        content=None,
                        error="unknown_error",
                    )
                )
        return responses

    @property
    def id(self) -> str:
        """后端标识。"""
        return "cube_sandbox"
