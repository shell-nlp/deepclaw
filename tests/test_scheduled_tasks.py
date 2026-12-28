import asyncio
import importlib
import os
from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

from deepclaw.middleware.cron.schedule_store import ScheduleStore, next_occurrence, utc_now
from deepclaw.middleware.cron.schemas import ScheduleRequest
from deepclaw.web_backend.auth.dependencies import CurrentActor, require_authenticated_actor

POSTGRES_URL = os.getenv("SCHEDULE_TEST_POSTGRES_URL")


@pytest.mark.parametrize(("cron", "expected_seconds"), [
    ("* * * * *", 53),
    ("*/10 * * * * *", 3),
])
def test_cron_precision(cron, expected_seconds):
    """验证旧的分钟表达式和新秒字段的下次执行时间。

    Args:
        cron: 待计算的 Cron 表达式。
        expected_seconds: 距离下一次执行的预期秒数。
    """
    now = datetime(2026, 11, 24, 1, 0, 7)
    settings = ScheduleRequest(name="周期测试", content="提醒", cron=cron)
    assert next_occurrence(settings, now) == now + timedelta(seconds=expected_seconds)


def test_second_interval_keeps_cadence(tmp_path, monkeypatch):
    """验证秒级间隔过期补领后保持原调度节奏，同一任务串行执行。

    Args:
        tmp_path: SQLite 测试目录。
        monkeypatch: 测试时钟替换工具。
    """
    store_module = importlib.import_module("deepclaw.middleware.cron.schedule_store")
    start = datetime(2026, 11, 24, 1)
    now = start
    monkeypatch.setattr(store_module, "utc_now", lambda: now)

    async def run():
        """通过数据库验收固定间隔任务。

        Args:
            无。
        """
        nonlocal now
        store = ScheduleStore(f"sqlite:///{tmp_path / 'interval.db'}")
        try:
            task = await store.save("owner", ScheduleRequest(
                name="十秒提醒", content="提醒", interval_seconds=10,
            ))
            assert task.next_at == (start + timedelta(seconds=10)).replace(tzinfo=UTC)
            assert await store.claim() is None
            now = start + timedelta(seconds=32)
            claimed, _ = await store.claim()
            assert claimed.scheduled_at == start + timedelta(seconds=10)
            assert (await store.list_jobs("owner"))[0].next_at == (
                start + timedelta(seconds=40)
            ).replace(tzinfo=UTC)
            now = start + timedelta(seconds=41)
            assert await store.claim() is None
            assert await store.finish(claimed, status="succeeded", message="提醒")
            following, _ = await store.claim()
            assert following.scheduled_at == start + timedelta(seconds=40)
        finally:
            await store.engine.dispose()

    asyncio.run(run())


def test_generate_mode_runs_full_agent_graph(tmp_path, monkeypatch):
    """验证生成模式进入应用内完整智能体图并交付最终回答。

    Args:
        tmp_path: 对象存储测试目录。
        monkeypatch: 测试替换工具。
    """

    from deepclaw.middleware.cron import agent_runner
    from deepclaw.middleware.cron import executor
    from deepclaw.middleware.cron.agent_runner import AppScheduleAgentRunner

    captured: dict = {}

    class FakeGraph:
        """记录完整智能体调用参数的测试图。"""

        async def ainvoke(self, state, config):
            """保存图入参并返回工具调用后的最终回答。

            Args:
                state: 写入 LangGraph 的初始状态。
                config: LangGraph 运行配置。
            """

            captured["state"] = state
            captured["config"] = config
            captured["model"] = agent_runner.RUN_CHAT_MODEL.get()
            return {
                "messages": [
                    state["messages"][0],
                    AIMessage(content="", tool_calls=[{"name": "read_file", "args": {}, "id": "call-1"}]),
                    ToolMessage(content="工具结果", tool_call_id="call-1"),
                    AIMessage(content=[{"type": "text", "text": "完整智能体最终结果"}]),
                ]
            }

    class FakeRuntime:
        """返回测试图的运行时缓存。"""

        async def get_graph(self, app, agent, checkpointer, store, runtime_mode="standard", backend_type="local_shell"):
            """返回测试图并记录解析出的智能体。

            Args:
                app: 当前应用。
                agent: 当前智能体类。
                checkpointer: 检查点存储。
                store: 长期存储。
            """

            captured["agent"] = agent
            return FakeGraph()

    app = FastAPI()
    app.state.agent_registry = SimpleNamespace(resolve=lambda _: SimpleNamespace(agent_id="agent"))
    app.state.agent_runtime_cache = FakeRuntime()
    app.state.checkpointer = None
    app.state.store = None

    async def fake_find_chat_model(model_id):
        """返回测试用的当前默认聊天模型配置。

        Args:
            model_id: 请求的模型 ID，为空表示默认模型。
        """

        assert model_id is None
        return {
            "id": "chat-1", "type": "chat", "name": "test-model",
            "api_base": "http://127.0.0.1:9/v1", "api_key": "test-key",
            "request_headers": {}, "reasoning_efforts": [],
        }

    monkeypatch.setattr(agent_runner, "find_chat_model", fake_find_chat_model)
    run = executor.ScheduledRun(
        id="run-1",
        job_id="job-1",
        owner="owner",
        name="智能体任务",
        scheduled_at=datetime(2026, 12, 3, 8, 0),
        lease_until=datetime(2026, 12, 3, 8, 5),
    )
    task = ScheduleRequest(
        name="智能体任务",
        content="读取文件并生成经营分析",
        interval_seconds=60,
        mode="generate",
    )

    async def execute():
        """执行完整智能体并验证定时任务最终结果落库。

        Args:
            无。
        """

        content = await AppScheduleAgentRunner(app).generate(run, task)
        assert content == "完整智能体最终结果"
        assert captured["model"] is not None
        assert agent_runner.RUN_CHAT_MODEL.get() is None
        assert captured["state"]["user_id"] == "owner"
        assert captured["state"]["internet_search"] is True
        assert "读取文件并生成经营分析" in captured["state"]["messages"][0].content
        expected_run_path = run.response().scheduled_at.isoformat()
        assert expected_run_path in captured["state"]["messages"][0].content
        config = captured["config"]
        assert config["configurable"]["thread_id"] == "scheduled-task-run-1"
        assert config["configurable"]["checkpoint_ns"] == "scheduled-task"
        assert config["configurable"]["langgraph_auth_user"].identity == "owner"

        class FakeStore:
            """记录定时任务完成状态的存储。"""

            async def finish(self, target, *, status, message, filename=None):
                """保存测试结果。

                Args:
                    target: 当前执行记录。
                    status: 执行状态。
                    message: 执行结果。
                    filename: 可选产物名称。
                """

                captured["finished"] = (target.id, status, message, filename)
                return True

        class FakeRunner:
            """返回固定智能体正文的运行器。"""

            async def generate(self, target, settings):
                """记录生成调用并返回正文。

                Args:
                    target: 当前执行记录。
                    settings: 当前任务配置。
                """

                captured["delivered"] = (target.id, settings.mode)
                return "完整智能体最终结果"

        async def active_user(user_id):
            """返回有效账号。

            Args:
                user_id: 执行者账号。
            """

            return SimpleNamespace(is_active=True)

        monkeypatch.setattr(executor, "get_auth_service", lambda: SimpleNamespace(
            store=SimpleNamespace(get_user_by_user_id=active_user)
        ))
        await executor.deliver(FakeStore(), run, task, FakeRunner())
        assert captured["delivered"] == ("run-1", "generate")
        assert captured["finished"] == (
            "run-1", "succeeded", "完整智能体最终结果", None,
        )

    asyncio.run(execute())
@pytest.mark.parametrize("backend", [
    "sqlite", pytest.param("postgresql", marks=pytest.mark.skipif(
        not POSTGRES_URL, reason="需要临时 PostgreSQL 测试库"
    )),
])
def test_workers_deliver_once_and_share_results(backend, tmp_path, monkeypatch):
    """验证两个 worker 原子领取，结果可鉴权下载且保持账号隔离。

    Args:
        backend: 被验证的数据库类型。
        tmp_path: SQLite 和对象存储目录。
        monkeypatch: 测试替换工具。
    """
    from deepclaw.middleware.cron import executor
    from deepclaw.middleware.files.service import FileService
    from deepclaw.web_backend import files, schedules
    from deepclaw.web_backend.auth.rbac import dependencies as rbac_dependencies

    store_module = importlib.import_module("deepclaw.middleware.cron.schedule_store")
    url = POSTGRES_URL if backend == "postgresql" else f"sqlite:///{tmp_path / 'shared.db'}"
    store = ScheduleStore(url)
    second_store = ScheduleStore(url)
    monkeypatch.setattr(executor.settings, "OBJECT_STORAGE_PROVIDER", "local")
    monkeypatch.setattr(executor.settings, "LOCAL_STORAGE_ROOT", str(tmp_path / "objects"))
    monkeypatch.setattr(schedules, "get_schedule_store", lambda: store)
    library = FileService(url, executor.create_object_storage(executor.settings))
    monkeypatch.setattr(executor, "get_file_service", lambda: library)
    monkeypatch.setattr(files, "get_file_service", lambda: library)
    file_write_allowed = False

    async def can_write_file(user_id, path, action):
        """模拟账号文件写权限的授予和拒绝。

        Args:
            user_id: 任务所属账号。
            path: 待检查的功能路径。
            action: 待检查的操作。
        """
        return (user_id, path, action) == ("owner", "/api/files", "write") and file_write_allowed

    monkeypatch.setattr(executor, "agent_has_permission", can_write_file)

    async def active_user(user_id):
        """模拟执行任务时查到有效账号。

        Args:
            user_id: 执行者账号。
        """
        return SimpleNamespace(is_active=True)

    monkeypatch.setattr(executor, "get_auth_service", lambda: SimpleNamespace(
        store=SimpleNamespace(get_user_by_user_id=active_user)
    ))
    owner = SimpleNamespace(id="owner")
    grants = {"read", "write"}

    def is_allowed(actor, *, path, action, owner):
        """为定时任务测试提供可撤销的角色权限。

        Args:
            actor: 当前测试账号。
            path: 授权功能路径。
            action: 授权动作。
            owner: 资源归属。
        """
        return (path == "/api/schedules" and action in grants) or (path == "/api/files" and action == "read")

    monkeypatch.setattr(rbac_dependencies, "is_allowed", is_allowed)

    def current_actor():
        """返回当前登录账号。

        Args:
            无。
        """
        return CurrentActor(is_guest=False, user_id=owner.id, email=None, role="user")

    app = FastAPI()
    app.dependency_overrides[require_authenticated_actor] = current_actor
    app.include_router(schedules.router)
    app.include_router(files.router)
    now = utc_now()
    run_at = (now + timedelta(seconds=10)).replace(tzinfo=UTC)
    with TestClient(app) as client:
        grants.remove("read")
        assert client.get("/api/schedules").status_code == 403
        assert client.get("/api/schedules/notifications").status_code == 403
        grants.add("read")
        grants.remove("write")
        assert client.get("/api/schedules").status_code == 200
        assert client.post("/api/schedules", json={
            "name": "未授权任务", "content": "测试", "interval_seconds": 10,
        }).status_code == 403
        grants.add("write")
        for output in ("notification", "md", "docx"):
            task = ScheduleRequest(name="中文通知", content="测试正文", run_at=run_at, output=output)
            res = client.post("/api/schedules", json=task.model_dump(mode="json"))
            assert res.status_code == 201, res.text
        jobs = client.get("/api/schedules").json()
        assert len(jobs) == 3
        job_id = jobs[0]["id"]
        enabled_path = "/api/schedules/" + job_id + "/enabled"
        paused = client.patch(enabled_path, json={"enabled": False})
        assert paused.status_code == 200
        assert paused.json()["next_at"] is None
        owner.id = "other"
        assert client.patch(enabled_path, json={"enabled": True}).status_code == 404
        assert client.delete("/api/schedules/" + job_id).status_code == 404
        assert client.get("/api/schedules").json() == []
        owner.id = "owner"
        started = client.patch(enabled_path, json={"enabled": True})
        assert started.status_code == 200
        assert started.json()["next_at"]

        monkeypatch.setattr(store_module, "utc_now", lambda: now + timedelta(seconds=11))

        async def execute():
            """在两个连接池间竞争领取并投递所有到期任务。

            Args:
                无。
            """
            nonlocal file_write_allowed
            delivered = set()
            while len(delivered) < 3:
                results = await asyncio.gather(store.claim(), second_store.claim())
                claims = [result for result in results if result is not None]
                assert claims
                for run, settings in claims:
                    assert run.job_id not in delivered
                    delivered.add(run.job_id)
                    file_write_allowed = settings.output == "docx"
                    await executor.deliver(store, run, settings)
            assert await store.claim() is None

        client.portal.call(execute)
        assert [row["extension"] for row in client.get("/api/files").json()["files"]] == [".docx"]
        file_write_allowed = True

        async def backfill():
            """验证两个 worker 同时补录历史产物只登记一次。"""
            await asyncio.gather(
                executor.backfill_artifacts(store), executor.backfill_artifacts(second_store),
            )
            await executor.backfill_artifacts(store)

        client.portal.call(backfill)
        library_files = client.get("/api/files").json()["files"]
        assert sorted(row["extension"] for row in library_files) == [".docx", ".md"]
        for row in library_files:
            preview = client.get(f"/api/files/{row['file_id']}/preview")
            assert preview.status_code == 200
            assert "测试正文" in preview.text
        owner.id = "other"
        assert client.get("/api/files").json()["files"] == []
        assert client.get(library_files[0]["download_url"]).status_code == 404
        owner.id = "owner"
        payload = client.get("/api/schedules/notifications").json()
        assert payload["unread"] == 3
        for listed_job in client.get("/api/schedules").json():
            history = listed_job["history"]
            assert history["total"] == history["succeeded"] == 1
            assert history["last_scheduled_at"]
        history_path = "/api/schedules/notifications"
        filtered = client.get(history_path, params={"job_id": job_id}).json()
        assert filtered["unread"] == 1
        assert [item["job_id"] for item in filtered["items"]] == [job_id]
        owner.id = "other"
        assert client.get(history_path, params={"job_id": job_id}).json()["items"] == []
        owner.id = "owner"
        for item in payload["items"]:
            assert item["status"] == "succeeded", item
            assert item["scheduled_at"] and item["finished_at"]
            if not item["filename"]:
                assert item["message"] == "测试正文"
                continue
            path = "/api/schedules/notifications/" + item["id"] + "/file"
            response = client.get(path)
            assert response.status_code == 200
            if item["filename"].endswith(".md"):
                assert response.text == "测试正文"
            else:
                assert Document(BytesIO(response.content)).paragraphs[0].text == "测试正文"
            owner.id = "other"
            assert client.get(path).status_code == 404
            owner.id = "owner"
        ids = [item["id"] for item in payload["items"]]
        assert client.post("/api/schedules/notifications/read", json={"ids": ids}).status_code == 204
        assert client.get("/api/schedules/notifications").json()["unread"] == 0
        attachment = next(item for item in payload["items"] if item["filename"])
        notification_path = "/api/schedules/notifications/" + attachment["id"]
        affected_job_id = attachment["job_id"]
        owner.id = "other"
        assert client.delete(notification_path).status_code == 404
        owner.id = "owner"
        assert client.delete(notification_path).status_code == 204
        # 删除通知只隐藏通知项，执行历史和成功次数必须保持不变。
        assert len(client.get("/api/schedules/notifications").json()["items"]) == 2
        affected_history = client.get(f"/api/schedules/{affected_job_id}/runs").json()["items"]
        assert any(item["id"] == attachment["id"] for item in affected_history)
        affected_job = next(item for item in client.get("/api/schedules").json() if item["id"] == affected_job_id)
        assert affected_job["history"]["total"] == affected_job["history"]["succeeded"] == 1
        assert client.get(notification_path + "/file").status_code == 200
        assert client.delete("/api/schedules/" + job_id).status_code == 204
        assert len(client.get("/api/schedules/notifications").json()["items"]) == 2
        assert len(list((tmp_path / "objects" / executor.BUCKET).rglob("*.*"))) == 2
        assert len(client.get("/api/files").json()["files"]) == 2
        assert all(client.get(row["download_url"]).status_code == 200 for row in library_files)
        client.portal.call(library.engine.dispose)
        client.portal.call(second_store.engine.dispose)
        client.portal.call(store.engine.dispose)
