from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Self

from fastmcp import Client
from fastmcp.client.progress import ProgressHandler
from fastmcp.client.transports import SSETransport, StdioTransport, StreamableHttpTransport
from fastmcp.client.transports.base import ClientTransport, TransportOptions
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, StructuredTool, ToolException
from mcp.types import (
    AudioContent,
    BlobResourceContents,
    CallToolResult,
    EmbeddedResource,
    ImageContent,
    ResourceLink,
    TextContent,
    TextResourceContents,
    Tool as MCPTool,
)

ProgressCallback = ProgressHandler
HttpClientFactory = Callable[..., Any]


class _EncodingStdioTransport(ClientTransport):
    """保留 stdio 编码配置的 FastMCP 传输适配器。"""

    def __init__(self, params: StdioServerParameters) -> None:
        """保存官方 stdio 参数。

        Args:
            params: 官方 MCP stdio 启动参数。
        """
        self.params = params

    @asynccontextmanager
    async def connect_session(
        self,
        *,
        transport_options: TransportOptions | None = None,
        **session_kwargs: Any,
    ) -> AsyncGenerator[ClientSession, None]:
        """建立保留编码配置的 stdio 会话。

        Args:
            transport_options: FastMCP 传输选项，当前不使用。
            session_kwargs: 传给 ClientSession 的参数。
        """
        del transport_options
        async with stdio_client(self.params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream, **session_kwargs) as session:
                yield session


def _ensure_dict(value: Any, *, name: str) -> dict[str, Any]:
    """校验并返回字典值。

    Args:
        value: 待校验的值。
        name: 报错时显示的名称。
    """
    if not isinstance(value, dict):
        raise TypeError(f"`{name}` must be a dict")
    return value


def _load_json_config(config: str | Path | dict[str, Any]) -> dict[str, Any]:
    """读取 JSON 配置文件或直接返回字典配置。

    Args:
        config: 配置文件路径或配置字典。
    """
    if isinstance(config, dict):
        return config
    path = Path(config)
    return _ensure_dict(json.loads(path.read_text(encoding="utf-8")), name="config")


def _infer_transport(server_config: dict[str, Any]) -> str:
    """从服务配置推断 MCP 传输类型。

    Args:
        server_config: 单个 MCP 服务配置。
    """
    transport = server_config.get("type")
    if transport is None:
        if "command" in server_config:
            return "stdio"
        if "url" in server_config:
            return "streamable-http"
        raise ValueError("Unable to infer MCP transport from server config")

    normalized = str(transport).strip().lower()
    aliases = {
        "stdio": "stdio",
        "sse": "sse",
        "http": "streamable-http",
        "streamablehttp": "streamable-http",
        "streamable-http": "streamable-http",
        "streamable_http": "streamable-http",
    }
    if normalized not in aliases:
        raise ValueError(f"Unsupported MCP transport: {transport!r}")
    return aliases[normalized]


def _tool_name(
    tool: MCPTool,
    *,
    server_name: str | None = None,
    tool_name_prefix: bool = False,
) -> str:
    """生成 MCP 工具在 LangChain 中的名称。

    Args:
        tool: MCP 工具定义。
        server_name: MCP 服务名称。
        tool_name_prefix: 是否在工具名前加服务名前缀。
    """
    if server_name and tool_name_prefix:
        return f"{server_name}_{tool.name}"
    return tool.name


def _dump_model(value: Any) -> Any:
    """把 Pydantic 模型转换为可序列化字典。

    Args:
        value: 待转换的值。
    """
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    return value


def _stringify_embedded_resource(resource: Any) -> str:
    """把内嵌资源转换为文本表示。

    Args:
        resource: MCP 内嵌资源。
    """
    if isinstance(resource, TextResourceContents):
        return resource.text
    if isinstance(resource, BlobResourceContents):
        return (
            f"[resource blob uri={resource.uri} mime_type={resource.mime_type} "
            f"size={len(resource.blob)}]"
        )
    if isinstance(resource, ResourceLink):
        return f"[resource link name={resource.name} uri={resource.uri}]"
    return json.dumps(_dump_model(resource), ensure_ascii=False)


def _stringify_content_block(block: Any) -> str:
    """把 MCP 内容块转换为文本表示。

    Args:
        block: MCP 内容块。
    """
    if isinstance(block, TextContent):
        return block.text
    if isinstance(block, ImageContent):
        return f"[image mime_type={block.mime_type} size={len(block.data)}]"
    if isinstance(block, AudioContent):
        return f"[audio mime_type={block.mime_type} size={len(block.data)}]"
    if isinstance(block, EmbeddedResource):
        return _stringify_embedded_resource(block.resource)
    return json.dumps(_dump_model(block), ensure_ascii=False)


def _convert_tool_result(result: CallToolResult) -> tuple[str, dict[str, Any]]:
    """把 MCP 工具结果转换为 LangChain 文本和结构化 artifact。

    Args:
        result: MCP 工具调用结果。
    """
    content = "\n\n".join(
        text
        for text in (_stringify_content_block(block) for block in result.content)
        if text
    )

    artifact: dict[str, Any] = {
        "is_error": result.is_error,
        "content": [_dump_model(block) for block in result.content],
    }
    if result.structured_content is not None:
        artifact["structured_content"] = result.structured_content
    if result.meta is not None:
        artifact["meta"] = result.meta

    if not content and result.structured_content is not None:
        content = json.dumps(result.structured_content, ensure_ascii=False)

    return content, artifact


def _extract_call_meta(config: RunnableConfig | None) -> dict[str, Any] | None:
    """从 RunnableConfig 提取单次 MCP 调用元数据。

    Args:
        config: LangChain 运行配置。
    """
    if config is None:
        return None

    metadata = config.get("metadata")
    if not isinstance(metadata, dict):
        return None

    call_meta = metadata.get("mcp_meta")
    if call_meta is None:
        return None
    if not isinstance(call_meta, dict):
        raise TypeError("`config.metadata.mcp_meta` must be a dict")
    return call_meta


def _extract_progress_callback(
    config: RunnableConfig | None,
) -> ProgressCallback | None:
    """从 RunnableConfig 提取单次 MCP 进度回调。

    Args:
        config: LangChain 运行配置。
    """
    if config is None:
        return None

    metadata = config.get("metadata")
    if not isinstance(metadata, dict):
        return None

    callback = metadata.get("mcp_progress_callback")
    if callback is None:
        return None
    if not callable(callback):
        raise TypeError("`config.metadata.mcp_progress_callback` must be callable")
    return callback


def _resolve_timeout(server_config: dict[str, Any]) -> float | None:
    """读取 MCP 请求超时并转换为秒。

    Args:
        server_config: 单个 MCP 服务配置。
    """
    timeout = server_config.get("timeout")
    if timeout is None:
        return None
    try:
        return float(timeout)
    except (TypeError, ValueError) as exc:
        raise ValueError("MCP timeout 必须是数字。") from exc


def resolve_mcp_verify_ssl(config: dict[str, Any]) -> bool:
    """读取单个远程 MCP 服务的证书校验设置。

    Args:
        config: 单个服务的连接配置。
    """
    verify_ssl = config.get("verify_ssl", False)
    if not isinstance(verify_ssl, bool):
        raise ValueError("verify_ssl 必须是 JSON 布尔值。")
    return verify_ssl


def _build_transport(
    server_config: dict[str, Any],
    *,
    http_client_factory: HttpClientFactory | None = None,
) -> Any:
    """根据服务配置构建 FastMCP 传输对象。

    Args:
        server_config: 单个 MCP 服务配置。
        http_client_factory: 可选的自定义 HTTP 客户端工厂。
    """
    config = _ensure_dict(server_config, name="server_config")
    transport = _infer_transport(config)

    if transport == "stdio":
        command = config.get("command")
        if not isinstance(command, str) or not command:
            raise ValueError("stdio MCP config requires a non-empty `command`")
        params = StdioServerParameters(
            command=command,
            args=list(config.get("args") or []),
            env=config.get("env"),
            cwd=config.get("cwd"),
            encoding=config.get("encoding", "utf-8"),
            encoding_error_handler=config.get("encoding_error_handler", "strict"),
        )
        if params.encoding != "utf-8" or params.encoding_error_handler != "strict":
            return _EncodingStdioTransport(params)
        return StdioTransport(
            command=command,
            args=list(config.get("args") or []),
            env=config.get("env"),
            cwd=config.get("cwd"),
            keep_alive=False,
        )

    url = config.get("url")
    if not isinstance(url, str) or not url:
        raise ValueError(f"{transport} MCP config requires a non-empty `url`")
    headers = config.get("headers")
    if headers is not None and not isinstance(headers, dict):
        raise ValueError("MCP headers 必须是对象。")

    verify_ssl = resolve_mcp_verify_ssl(config)
    verify = None if http_client_factory is not None else verify_ssl

    if transport == "sse":
        return SSETransport(
            url=url,
            headers=headers,
            sse_read_timeout=config.get("sse_read_timeout"),
            httpx_client_factory=http_client_factory,
            verify=verify,
        )

    return StreamableHttpTransport(
        url=url,
        headers=headers,
        httpx_client_factory=http_client_factory,
        verify=verify,
    )


def _build_client(
    server_config: dict[str, Any],
    *,
    server_name: str | None = None,
    http_client_factory: HttpClientFactory | None = None,
    extensions: Sequence[Any] | None = None,
) -> Client:
    """根据服务配置构建 FastMCP Client。

    Args:
        server_config: 单个 MCP 服务配置。
        server_name: MCP 服务名称。
        http_client_factory: 可选的自定义 HTTP 客户端工厂。
        extensions: 可选的 FastMCP 客户端扩展。
    """
    transport = _build_transport(server_config, http_client_factory=http_client_factory)
    timeout = _resolve_timeout(server_config)
    return Client(transport, name=server_name, timeout=timeout, extensions=extensions)


async def _call_tool(
    client: Any,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    progress_callback: ProgressCallback | None = None,
    meta: dict[str, Any] | None = None,
) -> CallToolResult:
    """通过 FastMCP Client 或兼容的 MCP session 调用工具。

    Args:
        client: FastMCP Client 或兼容的 MCP session。
        tool_name: 工具名称。
        arguments: 工具参数。
        progress_callback: 可选的进度回调。
        meta: 可选的 MCP `_meta`。
    """
    if hasattr(client, "call_tool_mcp"):
        return await client.call_tool_mcp(
            tool_name,
            arguments,
            progress_handler=progress_callback,
            meta=meta,
        )
    return await client.call_tool(
        tool_name,
        arguments,
        progress_callback=progress_callback,
        meta=meta,
    )


def convert_mcp_tool_to_langchain_tool(
    client: Any,
    tool: MCPTool,
    *,
    server_name: str | None = None,
    tool_name_prefix: bool = False,
    progress_callback: ProgressCallback | None = None,
) -> BaseTool:
    """把一个 MCP 工具转换为 LangChain StructuredTool。

    Args:
        client: FastMCP Client 或兼容的 MCP session。
        tool: MCP 工具定义。
        server_name: MCP 服务名称。
        tool_name_prefix: 是否在工具名前加服务名前缀。
        progress_callback: 默认进度回调。
    """

    async def coroutine(
        config: RunnableConfig = None,
        **arguments: Any,
    ) -> tuple[str, dict[str, Any]]:
        """执行 MCP 工具并转换结果。

        Args:
            config: LangChain 运行配置。
            arguments: MCP 工具参数。
        """
        result = await _call_tool(
            client,
            tool.name,
            arguments,
            progress_callback=_extract_progress_callback(config) or progress_callback,
            meta=_extract_call_meta(config),
        )
        content, artifact = _convert_tool_result(result)
        if result.is_error:
            raise ToolException(content or f"MCP tool {tool.name!r} returned an error")
        return content, artifact

    def func(
        config: RunnableConfig = None,
        **arguments: Any,
    ) -> tuple[str, dict[str, Any]]:
        """在同步调用中执行 MCP 工具。

        Args:
            config: LangChain 运行配置。
            arguments: MCP 工具参数。
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coroutine(config=config, **arguments))
        msg = "Synchronous invoke is not supported in a running event loop; use `ainvoke` instead."
        raise RuntimeError(msg)

    metadata: dict[str, Any] = {
        "source": "mcp_client",
        "mcp_tool_name": tool.name,
    }
    if server_name is not None:
        metadata["mcp_server_name"] = server_name
    if tool.title is not None:
        metadata["title"] = tool.title
    if tool.annotations is not None:
        metadata["annotations"] = _dump_model(tool.annotations)
    if tool.meta is not None:
        metadata["meta"] = tool.meta
    if tool.output_schema is not None:
        metadata["output_schema"] = tool.output_schema
    if tool.execution is not None:
        metadata["execution"] = _dump_model(tool.execution)

    return StructuredTool(
        name=_tool_name(
            tool,
            server_name=server_name,
            tool_name_prefix=tool_name_prefix,
        ),
        description=tool.description or tool.title or tool.name,
        args_schema=tool.input_schema or {"type": "object", "properties": {}},
        func=func,
        coroutine=coroutine,
        response_format="content_and_artifact",
        metadata=metadata,
    )


def convert_mcp_tool_to_langchain_tool_from_config(
    mcp_config: str | Path | dict[str, Any],
    tool: MCPTool,
    *,
    server_name: str,
    tool_name_prefix: bool = False,
    progress_callback: ProgressCallback | None = None,
    http_client_factory: HttpClientFactory | None = None,
) -> BaseTool:
    """把按次重连的 MCP 工具转换为 LangChain 工具。

    Args:
        mcp_config: 完整的 MCP 配置。
        tool: MCP 工具定义。
        server_name: MCP 服务名称。
        tool_name_prefix: 是否在工具名前加服务名前缀。
        progress_callback: 默认进度回调。
        http_client_factory: 可选的自定义 HTTP 客户端工厂。
    """

    config_source = _load_json_config(mcp_config)

    async def coroutine(
        runnable_config: RunnableConfig = None,
        **arguments: Any,
    ) -> tuple[str, dict[str, Any]]:
        """按次连接并执行 MCP 工具。

        Args:
            runnable_config: LangChain 运行配置。
            arguments: MCP 工具参数。
        """
        client = StreamableHttpMCPClient.from_mcp_config(
            config_source,
            server_name,
            tool_name_prefix=tool_name_prefix,
            progress_callback=progress_callback,
            http_client_factory=http_client_factory,
        )
        async with client:
            result = await _call_tool(
                client._require_session(),
                tool.name,
                arguments,
                progress_callback=_extract_progress_callback(runnable_config)
                or progress_callback,
                meta=_extract_call_meta(runnable_config),
            )
        content, artifact = _convert_tool_result(result)
        if result.is_error:
            raise ToolException(content or f"MCP tool {tool.name!r} returned an error")
        return content, artifact

    def func(
        runnable_config: RunnableConfig = None,
        **arguments: Any,
    ) -> tuple[str, dict[str, Any]]:
        """在同步调用中按次连接并执行 MCP 工具。

        Args:
            runnable_config: LangChain 运行配置。
            arguments: MCP 工具参数。
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coroutine(runnable_config=runnable_config, **arguments))
        msg = "Synchronous invoke is not supported in a running event loop; use `ainvoke` instead."
        raise RuntimeError(msg)

    metadata: dict[str, Any] = {
        "source": "mcp_client",
        "mcp_tool_name": tool.name,
    }
    if server_name is not None:
        metadata["mcp_server_name"] = server_name
    if tool.title is not None:
        metadata["title"] = tool.title
    if tool.annotations is not None:
        metadata["annotations"] = _dump_model(tool.annotations)
    if tool.meta is not None:
        metadata["meta"] = tool.meta
    if tool.output_schema is not None:
        metadata["output_schema"] = tool.output_schema
    if tool.execution is not None:
        metadata["execution"] = _dump_model(tool.execution)

    return StructuredTool(
        name=_tool_name(
            tool,
            server_name=server_name,
            tool_name_prefix=tool_name_prefix,
        ),
        description=tool.description or tool.title or tool.name,
        args_schema=tool.input_schema or {"type": "object", "properties": {}},
        func=func,
        coroutine=coroutine,
        response_format="content_and_artifact",
        metadata=metadata,
    )


async def list_mcp_tools(client: Any) -> list[MCPTool]:
    """读取 MCP 工具列表，FastMCP 会自动处理分页。

    Args:
        client: FastMCP Client 或兼容的 MCP session。
    """
    result = await client.list_tools()
    if isinstance(result, list):
        return result
    return list(result.tools)


async def convert_client_tools_to_langchain_tools(
    client: Any,
    tools: Sequence[MCPTool],
    *,
    server_name: str | None = None,
    tool_name_prefix: bool = False,
    progress_callback: ProgressCallback | None = None,
) -> list[BaseTool]:
    """批量转换 MCP 工具。

    Args:
        client: FastMCP Client 或兼容的 MCP session。
        tools: MCP 工具定义列表。
        server_name: MCP 服务名称。
        tool_name_prefix: 是否在工具名前加服务名前缀。
        progress_callback: 默认进度回调。
    """
    return [
        convert_mcp_tool_to_langchain_tool(
            client,
            tool,
            server_name=server_name,
            tool_name_prefix=tool_name_prefix,
            progress_callback=progress_callback,
        )
        for tool in tools
    ]


async def load_langchain_tools_from_session(
    client: Any,
    *,
    server_name: str | None = None,
    tool_name_prefix: bool = False,
    progress_callback: ProgressCallback | None = None,
) -> list[BaseTool]:
    """从已连接的 MCP 客户端读取并转换工具。

    Args:
        client: FastMCP Client 或兼容的 MCP session。
        server_name: MCP 服务名称。
        tool_name_prefix: 是否在工具名前加服务名前缀。
        progress_callback: 默认进度回调。
    """
    tools = await list_mcp_tools(client)
    return await convert_client_tools_to_langchain_tools(
        client,
        tools,
        server_name=server_name,
        tool_name_prefix=tool_name_prefix,
        progress_callback=progress_callback,
    )


async def load_langchain_tools_from_mcp_config(
    config: str | Path | dict[str, Any],
    *,
    server_name: str,
    tool_name_prefix: bool = False,
    progress_callback: ProgressCallback | None = None,
    http_client_factory: HttpClientFactory | None = None,
) -> list[BaseTool]:
    """读取 MCP 工具定义，并构建按次重连的 LangChain 工具。

    Args:
        config: 完整的 MCP 配置。
        server_name: MCP 服务名称。
        tool_name_prefix: 是否在工具名前加服务名前缀。
        progress_callback: 默认进度回调。
        http_client_factory: 可选的自定义 HTTP 客户端工厂。
    """
    async with StreamableHttpMCPClient.from_mcp_config(
        config,
        server_name,
        tool_name_prefix=tool_name_prefix,
        progress_callback=progress_callback,
        http_client_factory=http_client_factory,
    ) as client:
        tools = await client.list_tools()

    config_source = _load_json_config(config)
    return [
        convert_mcp_tool_to_langchain_tool_from_config(
            config_source,
            tool,
            server_name=server_name,
            tool_name_prefix=tool_name_prefix,
            progress_callback=progress_callback,
            http_client_factory=http_client_factory,
        )
        for tool in tools
    ]


class StreamableHttpMCPClient:
    """基于 FastMCP Client 的 MCP 客户端兼容包装。"""

    def __init__(
        self,
        transport: str,
        *,
        server_name: str | None = None,
        tool_name_prefix: bool = False,
        transport_options: dict[str, Any] | None = None,
        terminate_on_close: bool = True,
        progress_callback: ProgressCallback | None = None,
        http_client_factory: HttpClientFactory | None = None,
        extensions: Sequence[Any] | None = None,
    ) -> None:
        """初始化 MCP 客户端包装。

        Args:
            transport: 传输类型或远程 URL。
            server_name: MCP 服务名称。
            tool_name_prefix: 是否在工具名前加服务名前缀。
            transport_options: 传输配置。
            terminate_on_close: 兼容旧接口，FastMCP 在上下文退出时关闭连接。
            progress_callback: 默认进度回调。
            http_client_factory: 可选的自定义 HTTP 客户端工厂。
            extensions: 可选的 FastMCP 客户端扩展。
        """
        known_transports = {"stdio", "sse", "streamable-http"}
        if transport in known_transports:
            server_config = {"type": transport, **(transport_options or {})}
        else:
            server_config = {
                "type": "streamable-http",
                "url": transport,
                "terminate_on_close": terminate_on_close,
                **(transport_options or {}),
            }
        self.server_name = server_name
        self.tool_name_prefix = tool_name_prefix
        self.progress_callback = progress_callback
        self._client = _build_client(
            server_config,
            server_name=server_name,
            http_client_factory=http_client_factory,
            extensions=extensions,
        )

    @classmethod
    def from_server_config(
        cls,
        server_name: str,
        server_config: dict[str, Any],
        *,
        tool_name_prefix: bool = False,
        progress_callback: ProgressCallback | None = None,
        http_client_factory: HttpClientFactory | None = None,
        extensions: Sequence[Any] | None = None,
    ) -> Self:
        """从单个服务配置创建客户端。

        Args:
            server_name: MCP 服务名称。
            server_config: 单个 MCP 服务配置。
            tool_name_prefix: 是否在工具名前加服务名前缀。
            progress_callback: 默认进度回调。
            http_client_factory: 可选的自定义 HTTP 客户端工厂。
            extensions: 可选的 FastMCP 客户端扩展。
        """
        transport = _infer_transport(_ensure_dict(server_config, name="server_config"))
        return cls(
            transport,
            server_name=server_name,
            tool_name_prefix=tool_name_prefix,
            transport_options=server_config,
            progress_callback=progress_callback,
            http_client_factory=http_client_factory,
            extensions=extensions,
        )

    @classmethod
    def from_mcp_config(
        cls,
        config: str | Path | dict[str, Any],
        server_name: str,
        *,
        tool_name_prefix: bool = False,
        progress_callback: ProgressCallback | None = None,
        http_client_factory: HttpClientFactory | None = None,
        extensions: Sequence[Any] | None = None,
    ) -> Self:
        """从完整 MCP 配置中创建指定服务的客户端。

        Args:
            config: 完整 MCP 配置。
            server_name: MCP 服务名称。
            tool_name_prefix: 是否在工具名前加服务名前缀。
            progress_callback: 默认进度回调。
            http_client_factory: 可选的自定义 HTTP 客户端工厂。
            extensions: 可选的 FastMCP 客户端扩展。
        """
        root = _load_json_config(config)
        servers = _ensure_dict(root.get("mcpServers"), name="mcpServers")
        server_config = servers.get(server_name)
        if not isinstance(server_config, dict):
            raise KeyError(f"MCP server {server_name!r} not found in config")
        return cls.from_server_config(
            server_name,
            server_config,
            tool_name_prefix=tool_name_prefix,
            progress_callback=progress_callback,
            http_client_factory=http_client_factory,
            extensions=extensions,
        )

    async def __aenter__(self) -> Self:
        """连接 MCP 服务。"""
        await self._client.__aenter__()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        """断开 MCP 服务。

        Args:
            exc_type: 异常类型。
            exc: 异常实例。
            tb: 异常堆栈。
        """
        await self._client.__aexit__(exc_type, exc, tb)

    def _require_session(self) -> Client:
        """返回底层 FastMCP Client 以兼容旧调用方。"""
        return self._client

    @property
    def session(self) -> Client:
        """返回底层 FastMCP Client。"""
        return self._client

    async def list_tools(self) -> list[MCPTool]:
        """读取全部 MCP 工具。"""
        return await list_mcp_tools(self._client)

    async def load_langchain_tools(self) -> list[BaseTool]:
        """读取当前 MCP 服务的 LangChain 工具。"""
        return await load_langchain_tools_from_session(
            self._client,
            server_name=self.server_name,
            tool_name_prefix=self.tool_name_prefix,
            progress_callback=self.progress_callback,
        )


async def _print_progress(
    progress: float,
    total: float | None,
    message: str | None,
) -> None:
    """打印 MCP 进度通知。

    Args:
        progress: 当前进度。
        total: 总进度。
        message: 可选状态说明。
    """
    total_text = f"/{total}" if total is not None else ""
    message_text = f" {message}" if message else ""
    print(f"[progress] {progress}{total_text}{message_text}")


async def main() -> None:
    """运行本地 MCP 客户端示例。"""
    config = {
        "mcpServers": {
            "math": {
                "type": "streamable-http",
                "url": "http://localhost:49000/mcp",
            }
        }
    }

    async with StreamableHttpMCPClient.from_mcp_config(
        config,
        "math",
        tool_name_prefix=False,
        progress_callback=_print_progress,
    ) as client:
        mcp_tools = await client.list_tools()
        print(f"Available MCP tools: {[tool.name for tool in mcp_tools]}")

        tools = await client.load_langchain_tools()
        print(f"Converted LangChain tools: {[tool.name for tool in tools]}")
        result = await tools[0].ainvoke(
            {"a": 3, "b": 5},
            config={
                "metadata": {
                    "mcp_meta": {"userId": "u123456789"},
                    "mcp_progress_callback": _print_progress,
                }
            },
        )
        print(f"Call result: {result}")


if __name__ == "__main__":
    asyncio.run(main())
