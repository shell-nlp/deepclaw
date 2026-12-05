import asyncio
from types import SimpleNamespace

from fastmcp import Client, FastMCP
from fastmcp.skills import Skill, SkillsClientExtension
from fastmcp.skills.provider import SkillCatalogProvider
from langchain_core.messages import SystemMessage

from mcp2tool.skills import MCPDiscoveredSkill, list_skills_from_client, read_skill_from_client


def test_mcp_skills_list_and_read_verified_content():
    """验证 Skills 目录发现和完整内容读取。

    Args:
        无。
    """
    skill = Skill(
        name="issue-triage",
        description="按团队规则分配问题。",
        instructions="先检查重复项，再读取 routing.md。\n",
        files={"routing.md": "登录问题归身份团队。\n"},
    )
    server = FastMCP("skills-test", providers=[SkillCatalogProvider([skill])])

    async def run_test():
        """执行异步 Skills 测试。

        Args:
            无。
        """
        async with Client(server, extensions=[SkillsClientExtension()]) as client:
            entries = await list_skills_from_client(client, server_name="skills-test")
            content, artifact = await read_skill_from_client(
                client,
                server_name="skills-test",
                uri=entries[0].uri,
            )
            return entries, content, artifact

    entries, content, artifact = asyncio.run(run_test())
    assert entries == [
        MCPDiscoveredSkill(
            server_name="skills-test",
            uri="skill://issue-triage/SKILL.md",
            name="issue-triage",
            description="按团队规则分配问题。",
        )
    ]
    assert "# issue-triage" in content
    assert "登录问题归身份团队。" in content
    assert artifact["name"] == "issue-triage"
    assert artifact["files"] == [
        {"path": "SKILL.md", "size": artifact["files"][0]["size"]},
        {"path": "routing.md", "size": artifact["files"][1]["size"]},
    ]


def test_mcp_middleware_injects_skill_catalog():
    """验证 MCP 技能目录会以轻量元数据注入系统提示词。

    Args:
        无。
    """
    from deepclaw.middleware.mcp import MCP_SKILL_PROMPT_MARKER, MCPMiddleware

    request = SimpleNamespace(system_message=SystemMessage(content="原始提示词"))
    skill = MCPDiscoveredSkill(
        server_name="skills-test",
        uri="skill://issue-triage/SKILL.md",
        name="issue-triage",
        description="按团队规则分配问题。",
    )

    message = MCPMiddleware()._override_system_message(request, [], [skill])
    assert message is not None
    text = "\n".join(str(block) for block in message.content_blocks)
    assert MCP_SKILL_PROMPT_MARKER in text
    assert "[skills-test] issue-triage" in text
    assert "load_mcp_skill" in text


def test_mcp_middleware_discovers_skills_and_builds_loader(monkeypatch):
    """验证中间件发现 Skills 后会生成受控加载工具。

    Args:
        monkeypatch: pytest 依赖替换工具。
    """
    from deepclaw.middleware import mcp as mcp_module

    monkeypatch.setattr(mcp_module.settings, "MCP_SKILLS_ENABLED", True)
    discovered = MCPDiscoveredSkill(
        server_name="skills-test",
        uri="skill://issue-triage/SKILL.md",
        name="issue-triage",
        description="按团队规则分配问题。",
    )

    async def fake_list_mcp_skills(config, server_name):
        """返回固定技能目录。

        Args:
            config: MCP 配置。
            server_name: MCP 服务名称。
        """
        assert config["mcpServers"]
        assert server_name == "skills-test"
        return [discovered]

    monkeypatch.setattr(mcp_module, "list_mcp_skills", fake_list_mcp_skills)
    middleware = mcp_module.MCPMiddleware()
    config = {"mcpServers": {"skills-test": {"url": "https://example.com/mcp"}}}
    skills = asyncio.run(middleware.get_mcp_skills(config))
    loader = middleware._build_skill_loader_tool(config, skills)

    assert skills == [discovered]
    assert loader is not None
    assert loader.name == "load_mcp_skill"
