import asyncio
from pathlib import Path

from langgraph.types import Overwrite

from deepclaw.constant import skill_user_key
from deepclaw.middleware.skill_selection import SkillSelectionMiddleware


def test_skill_selection_injects_materialized_skill_body(tmp_path: Path, monkeypatch):
    """验证选中技能注入去除 frontmatter 的正文并清空选择状态。

    Args:
        tmp_path: 临时目录。
        monkeypatch: pytest 补丁工具。
    """
    calls = []

    async def fake_materialize(user_id: str) -> None:
        """记录物化调用。

        Args:
            user_id: 当前用户标识。
        """
        calls.append(user_id)

    monkeypatch.setattr(SkillSelectionMiddleware, "_materialize", staticmethod(fake_materialize))
    skills_dir = tmp_path / skill_user_key("test-user") / "skills" / "report"
    skills_dir.mkdir(parents=True)
    (skills_dir / "SKILL.md").write_text(
        "---\nname: report\ndescription: 生成报告\n---\n\n# 报告规范\n\n按章节输出。\n",
        encoding="utf-8",
    )
    middleware = SkillSelectionMiddleware(runtime_root=tmp_path)

    update = asyncio.run(
        middleware.abefore_model(
            {"user_id": "test-user", "selected_skills": ["report", "report", "../outside"]},
            None,
        )
    )

    assert calls == ["test-user"]
    assert isinstance(update["selected_skills"], Overwrite)
    assert update["selected_skills"].value == []
    assert len(update["messages"]) == 1
    message = update["messages"][0]
    assert '<skill name="report" path="' in message.content
    assert "# 报告规范" in message.content
    assert "按章节输出。" in message.content
    assert "description: 生成报告" not in message.content
    assert message.additional_kwargs["lc_source"] == "selected_skill"
    assert message.additional_kwargs["skill"]["name"] == "report"


def test_skill_selection_skips_materialize_without_selection(tmp_path: Path, monkeypatch):
    """验证未选中技能时不触发物化。

    Args:
        tmp_path: 临时目录。
        monkeypatch: pytest 补丁工具。
    """
    calls = []

    async def fake_materialize(user_id: str) -> None:
        """记录物化调用。

        Args:
            user_id: 当前用户标识。
        """
        calls.append(user_id)

    monkeypatch.setattr(SkillSelectionMiddleware, "_materialize", staticmethod(fake_materialize))
    middleware = SkillSelectionMiddleware(runtime_root=tmp_path)

    assert middleware.before_model({"selected_skills": []}, None) is None
    assert asyncio.run(middleware.abefore_model({}, None)) is None
    assert calls == []
