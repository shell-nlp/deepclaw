from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastmcp.skills import MCPSkill, Skill, SkillsClientExtension

from mcp2tool.fastmcp_to_langchain import StreamableHttpMCPClient


@dataclass(frozen=True)
class MCPDiscoveredSkill:
    """MCP Skills 扩展返回的轻量目录项。"""

    server_name: str
    uri: str
    name: str
    description: str


def _discovered_skill(server_name: str, entry: MCPSkill) -> MCPDiscoveredSkill:
    """把协议条目转换为宿主使用的技能目录项。

    Args:
        server_name: 提供技能的服务名称。
        entry: MCP Skills 协议条目。
    """
    frontmatter = entry.frontmatter.root
    name = str(frontmatter.get("name") or "").strip()
    description = str(frontmatter.get("description") or "").strip()
    if not name or not description:
        raise ValueError(f"MCP skill {entry.uri!r} 缺少 name 或 description")
    return MCPDiscoveredSkill(
        server_name=server_name,
        uri=entry.uri,
        name=name,
        description=description,
    )


def _decode_text(data: bytes) -> str | None:
    """尝试把技能文件按 UTF-8 解码。

    Args:
        data: 文件原始字节。
    """
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def format_mcp_skill(skill: Skill, *, server_name: str, uri: str) -> tuple[str, dict[str, Any]]:
    """把已验证的技能转换为模型可读文本和 artifact。

    Args:
        skill: 已通过 manifest 校验的技能。
        server_name: 技能来源服务。
        uri: 技能的 SKILL.md URI。
    """
    files = dict(skill.files)
    main_data = files.get("SKILL.md")
    if main_data is None:
        raise ValueError(f"MCP skill {uri!r} 缺少 SKILL.md")
    main_text = _decode_text(main_data)
    if main_text is None:
        raise ValueError(f"MCP skill {uri!r} 的 SKILL.md 不是 UTF-8 文本")

    sections = [f"# {skill.name}\n\n{skill.description}\n\n{main_text.strip()}"]
    file_summaries: list[dict[str, Any]] = []
    for path in sorted(files):
        data = files[path]
        file_summaries.append({"path": path, "size": len(data)})
        if path == "SKILL.md":
            continue
        text = _decode_text(data)
        if text is None:
            sections.append(f"## 文件 {path}\n\n[二进制文件，大小 {len(data)} 字节]")
        else:
            sections.append(f"## 文件 {path}\n\n{text}")

    artifact = {
        "server_name": server_name,
        "uri": uri,
        "name": skill.name,
        "description": skill.description,
        "files": file_summaries,
    }
    return "\n\n".join(sections), artifact


async def list_skills_from_client(client: Any, *, server_name: str) -> list[MCPDiscoveredSkill]:
    """从已连接的 FastMCP Client 读取技能目录。

    Args:
        client: 已启用 SkillsClientExtension 的 FastMCP Client。
        server_name: MCP 服务名称。
    """
    entries = await client.list_skills()
    return [_discovered_skill(server_name, entry) for entry in entries]


async def read_skill_from_client(client: Any, *, server_name: str, uri: str) -> tuple[str, dict[str, Any]]:
    """从已连接的 FastMCP Client 读取并校验一个技能。

    Args:
        client: 已启用 SkillsClientExtension 的 FastMCP Client。
        server_name: MCP 服务名称。
        uri: 技能的 SKILL.md URI。
    """
    skill = await client.read_skill(uri)
    return format_mcp_skill(skill, server_name=server_name, uri=uri)


def _is_skills_unsupported(exc: RuntimeError) -> bool:
    """判断异常是否表示服务端没有声明 Skills 扩展。

    Args:
        exc: list_skills/read_skill 抛出的运行时异常。
    """
    message = str(exc).lower()
    return any(
        marker in message
        for marker in (
            "does not advertise",
            "did not opt into",
            "requires a modern",
        )
    )


async def list_mcp_skills(config: dict[str, Any], server_name: str) -> list[MCPDiscoveredSkill]:
    """连接一个 MCP 服务并读取它声明的技能目录。

    Args:
        config: 完整 MCP 配置。
        server_name: MCP 服务名称。
    """
    async with StreamableHttpMCPClient.from_mcp_config(
        config,
        server_name,
        extensions=[SkillsClientExtension()],
    ) as client:
        try:
            return await list_skills_from_client(
                client._require_session(),
                server_name=server_name,
            )
        except RuntimeError as exc:
            if _is_skills_unsupported(exc):
                return []
            raise


async def load_mcp_skill(
    config: dict[str, Any],
    *,
    server_name: str,
    uri: str,
) -> tuple[str, dict[str, Any]]:
    """连接一个 MCP 服务并加载、验证指定技能。

    Args:
        config: 完整 MCP 配置。
        server_name: MCP 服务名称。
        uri: 技能的 SKILL.md URI。
    """
    async with StreamableHttpMCPClient.from_mcp_config(
        config,
        server_name,
        extensions=[SkillsClientExtension()],
    ) as client:
        return await read_skill_from_client(
            client._require_session(),
            server_name=server_name,
            uri=uri,
        )
