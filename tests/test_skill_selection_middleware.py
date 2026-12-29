import asyncio
from pathlib import Path

from langchain.agents.middleware import ExtendedModelResponse, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Overwrite

from deepclaw.constant import skill_user_key
from deepclaw.middleware.skill_selection import SkillSelectionMiddleware


def _build_request(state: dict) -> ModelRequest:
    """构造测试使用的模型请求。

    Args:
        state: 图状态。

    Returns:
        包含用户消息的模型请求。
    """
    return ModelRequest(
        model=None,
        messages=[HumanMessage(content="介绍一下这个技能")],
        state=state,
    )


def test_skill_selection_injects_materialized_skill_body(tmp_path: Path, monkeypatch):
    """验证选中技能正文只临时注入请求，并在最终回答后清空选择。

    Args:
        tmp_path: 临时目录。
        monkeypatch: pytest 补丁工具。
    """
    calls = []
    seen = []

    async def fake_materialize(user_id: str) -> None:
        """记录物化调用。

        Args:
            user_id: 当前用户标识。
        """
        calls.append(user_id)

    async def handler(request: ModelRequest) -> ModelResponse:
        """接收模型请求并返回普通回答。

        Args:
            request: 模型请求。
        """
        seen.append(request)
        return ModelResponse(result=[AIMessage(content="完成")])

    monkeypatch.setattr(SkillSelectionMiddleware, "_materialize", staticmethod(fake_materialize))
    skills_dir = tmp_path / skill_user_key("test-user") / "skills" / "report"
    skills_dir.mkdir(parents=True)
    (skills_dir / "SKILL.md").write_text(
        "---\nname: report\ndescription: 生成报告\n---\n\n# 报告规范\n\n按章节输出。\n",
        encoding="utf-8",
    )
    middleware = SkillSelectionMiddleware(runtime_root=tmp_path)
    request = _build_request(
        {"user_id": "test-user", "selected_skills": ["report", "report", "../outside"]}
    )

    response = asyncio.run(middleware.awrap_model_call(request, handler))

    assert calls == ["test-user"]
    assert len(request.messages) == 1
    assert len(seen) == 1
    assert len(seen[0].messages) == 2
    message = seen[0].messages[1]
    assert '<skill name="report" path="' in message.content
    assert "# 报告规范" in message.content
    assert "按章节输出。" in message.content
    assert "description: 生成报告" not in message.content
    assert message.additional_kwargs["lc_source"] == "selected_skill"
    assert message.additional_kwargs["skill"]["name"] == "report"
    assert isinstance(response, ExtendedModelResponse)
    assert response.model_response.result[0].content == "完成"
    cleared = response.command.update["selected_skills"]
    assert isinstance(cleared, Overwrite)
    assert cleared.value == []
    assert request.state["selected_skills"] == ["report", "report", "../outside"]


def test_skill_selection_keeps_selection_until_tool_calls_finish(tmp_path: Path, monkeypatch):
    """验证模型请求工具时保留技能选择，供后续模型调用继续注入。

    Args:
        tmp_path: 临时目录。
        monkeypatch: pytest 补丁工具。
    """
    seen = []

    async def fake_materialize(user_id: str) -> None:
        """忽略物化调用。

        Args:
            user_id: 当前用户标识。
        """

    async def handler(request: ModelRequest) -> ModelResponse:
        """返回需要继续调用工具的模型响应。

        Args:
            request: 模型请求。
        """
        seen.append(request)
        return ModelResponse(
            result=[
                AIMessage(
                    content="",
                    tool_calls=[{"name": "web_fetch", "args": {}, "id": "call_1"}],
                )
            ]
        )

    monkeypatch.setattr(SkillSelectionMiddleware, "_materialize", staticmethod(fake_materialize))
    skills_dir = tmp_path / skill_user_key("test-user") / "skills" / "news"
    skills_dir.mkdir(parents=True)
    (skills_dir / "SKILL.md").write_text("# 新闻参考\n\n先检索再回答。", encoding="utf-8")
    middleware = SkillSelectionMiddleware(runtime_root=tmp_path)
    request = _build_request({"user_id": "test-user", "selected_skills": ["news"]})

    first = asyncio.run(middleware.awrap_model_call(request, handler))
    second = asyncio.run(middleware.awrap_model_call(request, handler))

    assert isinstance(first, ModelResponse)
    assert isinstance(second, ModelResponse)
    assert len(seen) == 2
    assert all(len(item.messages) == 2 for item in seen)


def test_skill_selection_skips_materialize_without_selection(tmp_path: Path, monkeypatch):
    """验证未选中技能时不触发物化。

    Args:
        tmp_path: 临时目录。
        monkeypatch: pytest 补丁工具。
    """
    calls = []
    seen = []

    async def fake_materialize(user_id: str) -> None:
        """记录物化调用。

        Args:
            user_id: 当前用户标识。
        """
        calls.append(user_id)

    async def handler(request: ModelRequest) -> ModelResponse:
        """接收模型请求并返回普通回答。

        Args:
            request: 模型请求。
        """
        seen.append(request)
        return ModelResponse(result=[AIMessage(content="完成")])

    monkeypatch.setattr(SkillSelectionMiddleware, "_materialize", staticmethod(fake_materialize))
    middleware = SkillSelectionMiddleware(runtime_root=tmp_path)

    first = asyncio.run(middleware.awrap_model_call(_build_request({"selected_skills": []}), handler))
    second = asyncio.run(middleware.awrap_model_call(_build_request({}), handler))

    assert isinstance(first, ModelResponse)
    assert isinstance(second, ModelResponse)
    assert calls == []
    assert len(seen) == 2
    assert all(len(item.messages) == 1 for item in seen)
