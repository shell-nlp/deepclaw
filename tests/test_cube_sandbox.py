"""CubeSandbox 后端单元测试。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

pytest.importorskip("e2b")

from deepclaw.sandbox import cube_sandbox as cube_module
from deepclaw.sandbox import skills as sandbox_skills
from deepclaw.sandbox.cube_sandbox import CubeSandbox
from deepclaw.sandbox.naming import build_sandbox_volume_name
from deepclaw.settings import Settings, settings


class FakeVolume:
    """记录 volume 创建次数的测试替身。"""

    created: list[str] = []

    def __init__(self, name: str, volume_id: str | None = None):
        self.name = name
        self.volume_id = volume_id or f"vol-{name}"

    @classmethod
    def list(cls, **opts):
        return []

    @classmethod
    def create(cls, name: str, **opts):
        cls.created.append(name)
        return cls(name)

    @classmethod
    def connect(cls, volume_id: str, **opts):
        return cls("connected", volume_id)


class FakeResult:
    """命令执行结果测试替身。"""

    def __init__(self, stdout: str = "", stderr: str = "", exit_code: int = 0):
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = exit_code


class FakeCommands:
    """命令服务测试替身。"""

    def __init__(self):
        self.calls: list[tuple[str, int | None]] = []

    def run(self, command: str, timeout: int | None = None, **kwargs):
        self.calls.append((command, timeout))
        return FakeResult(stdout="out", stderr="err", exit_code=7)


class FakeFiles:
    """文件服务测试替身。"""

    def __init__(self):
        self.written_files: list[dict] = []
        self.single_writes: list[tuple[str, object]] = []

    def write_files(self, entries):
        self.written_files.extend(entries)

    def write(self, path: str, data):
        self.single_writes.append((path, data))

    def read(self, path: str, format: str = "text"):
        return bytearray(b"bytes-data")


class FakeSandbox:
    """沙箱实例测试替身。"""

    last_create_kwargs: dict | None = None
    last_connect_args: tuple | None = None

    def __init__(self, sandbox_id: str = "sbx-1"):
        self.sandbox_id = sandbox_id
        self.commands = FakeCommands()
        self.files = FakeFiles()
        self.timeout: int | None = None
        self.killed = False

    @classmethod
    def create(cls, **kwargs):
        cls.last_create_kwargs = kwargs
        return cls()

    @classmethod
    def connect(cls, sandbox_id: str, **kwargs):
        cls.last_connect_args = (sandbox_id, kwargs)
        return cls(sandbox_id)

    def set_timeout(self, timeout: int):
        self.timeout = timeout

    def kill(self):
        self.killed = True


class FakeStoreItem:
    """store 条目测试替身。"""

    def __init__(self, value: dict):
        self.value = value


class FakeStore:
    """内存 store 测试替身。"""

    def __init__(self):
        self.data: dict[tuple, FakeStoreItem] = {}

    def get(self, namespace, key):
        return self.data.get((namespace, key))

    def put(self, namespace, key, value):
        self.data[(namespace, key)] = FakeStoreItem(value)

    def delete(self, namespace, key):
        self.data.pop((namespace, key), None)


class FakeRuntime:
    """LangGraph runtime 测试替身。"""

    def __init__(self, user_id: str = "u1"):
        self.state = {"user_id": user_id}
        self.store = FakeStore()


def _patch_cube_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "CUBE_SANDBOX_API_URL", "http://cube:3000")
    monkeypatch.setattr(settings, "CUBE_SANDBOX_API_KEY", "test-key")
    monkeypatch.setattr(settings, "CUBE_SANDBOX_TEMPLATE", "tpl-test")
    monkeypatch.setattr(settings, "CUBE_SANDBOX_TIMEOUT_SECONDS", 900)
    monkeypatch.setattr(settings, "CUBE_SANDBOX_COMMAND_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(settings, "CUBE_SANDBOX_USE_VOLUMES", True)


def test_create_sandbox_uses_per_user_volumes(monkeypatch, tmp_path):
    """验证每个用户创建独立 volume，并挂载到私有目录。"""
    _patch_cube_settings(monkeypatch)
    monkeypatch.setattr(cube_module, "E2BSandbox", FakeSandbox)
    monkeypatch.setattr(cube_module, "Volume", FakeVolume)
    monkeypatch.setattr(sandbox_skills, "WORKSPACE_PATH", tmp_path / "missing")
    monkeypatch.setattr(sandbox_skills, "SKILL_RUNTIME_PATH", tmp_path / "runtime")
    FakeVolume.created.clear()

    sandbox = CubeSandbox().create_sandbox("User A")

    kwargs = FakeSandbox.last_create_kwargs
    assert kwargs is not None
    assert kwargs["template"] == "tpl-test"
    assert kwargs["timeout"] == 900
    assert kwargs["metadata"] == {"user_id": "User A"}
    assert kwargs["api_url"] == "http://cube:3000"
    assert kwargs["api_key"] == "test-key"
    assert set(kwargs["volume_mounts"]) == {"/.deepclaw", "/conversation_history"}
    volume_names = {volume.name for volume in kwargs["volume_mounts"].values()}
    assert build_sandbox_volume_name("deepclaw", "User A") in volume_names
    assert (
        build_sandbox_volume_name("deepclaw-conversation-history", "User A")
        in volume_names
    )
    assert any(
        "mkdir -p /.deepclaw/workspace/skills" in command
        for command, _ in sandbox.commands.calls
    )


def test_create_sandbox_without_volumes(monkeypatch, tmp_path):
    """验证关闭 volume 时不挂载宿主机目录。"""
    _patch_cube_settings(monkeypatch)
    monkeypatch.setattr(settings, "CUBE_SANDBOX_USE_VOLUMES", False)
    monkeypatch.setattr(cube_module, "E2BSandbox", FakeSandbox)
    monkeypatch.setattr(cube_module, "Volume", FakeVolume)
    monkeypatch.setattr(sandbox_skills, "WORKSPACE_PATH", tmp_path / "missing")
    monkeypatch.setattr(sandbox_skills, "SKILL_RUNTIME_PATH", tmp_path / "runtime")

    CubeSandbox().create_sandbox("User B")

    assert FakeSandbox.last_create_kwargs["volume_mounts"] is None


def test_execute_combines_stdout_stderr_and_exit_code(monkeypatch):
    """验证命令输出、stderr 和退出码正确透传。"""
    _patch_cube_settings(monkeypatch)
    backend = CubeSandbox()
    fake_sandbox = FakeSandbox()
    monkeypatch.setattr(backend, "get_sandbox", lambda: fake_sandbox)

    response = backend.execute("echo hi")

    assert response.output == "out\n[stderr]\nerr"
    assert response.exit_code == 7
    assert response.truncated is False
    assert fake_sandbox.commands.calls == [("echo hi", 60)]


def test_upload_and_download_files(monkeypatch):
    """验证文件批量上传和下载映射。"""
    _patch_cube_settings(monkeypatch)
    backend = CubeSandbox()
    fake_sandbox = FakeSandbox()
    monkeypatch.setattr(backend, "get_sandbox", lambda: fake_sandbox)

    uploads = backend.upload_files([("a.txt", b"alpha")])
    downloads = backend.download_files(["a.txt"])

    assert uploads[0].path == "a.txt"
    assert uploads[0].error is None
    assert fake_sandbox.files.written_files == [{"path": "a.txt", "data": b"alpha"}]
    assert downloads[0].content == b"bytes-data"
    assert downloads[0].error is None


def test_get_sandbox_reuses_stored_id(monkeypatch):
    """验证同一用户复用已记录沙箱，不重复创建。"""
    _patch_cube_settings(monkeypatch)
    runtime = FakeRuntime("u1")
    monkeypatch.setattr(cube_module, "get_runtime", lambda: runtime)

    backend = CubeSandbox()
    created: list[str] = []
    connected: list[str] = []
    monkeypatch.setattr(
        backend,
        "create_sandbox",
        lambda user_id: created.append(user_id) or FakeSandbox("sbx-new"),
    )
    monkeypatch.setattr(
        backend,
        "connect_sandbox",
        lambda sandbox_id: connected.append(sandbox_id) or FakeSandbox(sandbox_id),
    )

    first = backend.get_sandbox()
    second = backend.get_sandbox()

    assert first.sandbox_id == "sbx-new"
    assert second.sandbox_id == "sbx-new"
    assert created == ["u1"]
    assert connected == ["sbx-new"]
    assert runtime.store.get(("user_u1",), "cube_sandbox_id").value == {
        "sandbox_id": "sbx-new"
    }


def test_kill_middleware_reclaims_sandbox(monkeypatch):
    """验证中间件回收沙箱并清理 store。"""
    from deepclaw.middleware.sandbox import cube_sandbox_kill as kill_module

    runtime = FakeRuntime("u1")
    runtime.store.put(("user_u1",), "cube_sandbox_id", {"sandbox_id": "sbx-old"})
    fake_sandbox = FakeSandbox("sbx-old")
    monkeypatch.setattr(
        kill_module.cube_sandbox,
        "connect_sandbox",
        lambda sandbox_id: fake_sandbox,
    )

    kill_module.CubeSandboxKillMiddleware().after_agent({"user_id": "u1"}, runtime)

    assert fake_sandbox.killed is True
    assert runtime.store.get(("user_u1",), "cube_sandbox_id") is None


def test_cube_backend_requires_template():
    """验证 CubeSandbox 模式缺少模板时在启动期失败。"""
    with pytest.raises(ValidationError):
        Settings(
            BACKEND_TYPE="cube_sandbox",
            CUBE_SANDBOX_API_URL="http://cube:3000",
            CUBE_SANDBOX_TEMPLATE="",
        )


def test_cube_backend_accepts_template():
    """验证完整配置可正常实例化。"""
    configured = Settings(
        BACKEND_TYPE="cube_sandbox",
        CUBE_SANDBOX_API_URL="http://cube:3000",
        CUBE_SANDBOX_TEMPLATE="tpl-test",
    )

    assert configured.CUBE_SANDBOX_TEMPLATE == "tpl-test"
