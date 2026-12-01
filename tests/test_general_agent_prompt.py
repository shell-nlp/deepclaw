"""通用 Agent 默认系统提示词测试。"""

from __future__ import annotations

from pathlib import Path

import deepclaw.agents.general.agent as agent_module


def test_general_agent_loads_default_prompt_from_system_prompt_file() -> None:
    """验证默认提示词取自 system_prompt.md，不再是空字符串。

    Args:
        无。
    """
    prompt = agent_module.GeneralAgent.default_system_prompt

    assert prompt
    assert prompt.startswith("# 你是数据查询助手")
    assert "## 知识网络查询流程" in prompt
    assert "run_sql" in prompt
    # 只读约束只作用于 run_sql，不得限制文件生成、图表与定时任务等写能力。
    assert "禁止通过 run_sql 执行任何写操作" in prompt
    assert "不受本段限制" in prompt


def test_load_default_prompt_falls_back_to_empty_when_file_missing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    """验证提示词文件缺失时回退为空字符串，避免导入即失败。

    Args:
        monkeypatch: pytest 补丁工具。
        tmp_path: 临时目录。
    """
    monkeypatch.setattr(
        agent_module,
        "DEFAULT_SYSTEM_PROMPT_PATH",
        tmp_path / "missing.md",
    )

    assert agent_module.load_default_system_prompt() == ""
