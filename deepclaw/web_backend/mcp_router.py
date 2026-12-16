import asyncio
import ipaddress
import socket
from typing import Any

import httpx
import httpx2
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from deepclaw.middleware.mcp import MCPMiddleware, MCP_SERVER_LOAD_TIMEOUT_SECONDS
from deepclaw.web_backend.auth.rbac.dependencies import require_permission
from deepclaw.web_backend.mcp_store import McpGlobalConfigChangedError, get_mcp_config_store
from mcp2tool.fastmcp_to_langchain import StreamableHttpMCPClient, resolve_mcp_verify_ssl

router = APIRouter(prefix="/api/mcp", tags=["mcp"])
_BLOCKED_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "proxy-authorization", "upgrade"}


class McpGlobalConfigUpdateRequest(BaseModel):
    """全局 MCP 配置更新请求。"""

    enabled: bool
    configuration: dict[str, Any]
    expected_revision: int = Field(ge=1)


class McpGlobalConfigResponse(BaseModel):
    """管理员可读取和修改的全局 MCP 配置。"""

    enabled: bool
    configuration: dict[str, Any]
    revision: int


class McpToolsRequest(BaseModel):
    name: str = Field(min_length=1, max_length=256)
    server: dict[str, Any]


class McpToolResponse(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class _DiscoveryTransport(httpx2.AsyncHTTPTransport):
    def __init__(self, endpoint: httpx.URL, address: str, *, verify_ssl: bool) -> None:
        """绑定本次发现请求的原始地址与已校验的目标 IP。

        Args:
            endpoint: 已校验的远程 MCP 地址。
            address: 本次连接固定使用的 IP 地址。
            verify_ssl: 是否验证服务端 TLS 证书。
        """
        super().__init__(trust_env=False, verify=verify_ssl)
        self.endpoint = endpoint
        self.address = address

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        """仅向本次会话的原始来源发请求，保留 HTTP Host 与 TLS 校验。

        Args:
            request: MCP 客户端发出的 HTTP 请求。
        """
        url = request.url
        if (url.scheme, url.host, url.port) != (self.endpoint.scheme, self.endpoint.host, self.endpoint.port):
            raise httpx2.ConnectError("MCP origin changed")
        pinned_url = url.copy_with(host=self.address)
        pinned = httpx2.Request(
            request.method,
            pinned_url,
            headers=request.headers,
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": url.raw_host.decode("ascii")},
        )
        return await super().handle_async_request(pinned)


def _normalized_mcp_host(value: str) -> str:
    """规范化 MCP 主机名或 IP 字面量。

    Args:
        value: 待规范化的主机名或 IP。
    """
    return value.strip().strip("[]").rstrip(".").lower()


_METADATA_HOSTS = {
    "169.254.169.254",
    "100.100.100.200",
    "fd00:ec2::254",
    "metadata",
    "metadata.google.internal",
    "metadata.azure.com",
    "metadata.tencentyun.com",
    "instance-data.ec2.internal",
}


def _validated_ip_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """解析 IP 并把 IPv4-mapped IPv6 还原为 IPv4。

    Args:
        value: 套接字返回的 IP 字符串。
    """
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _mcp_address_restricted(
    endpoint: httpx.URL,
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    """判断 MCP 目标是否属于云元数据或明显受限地址。

    Args:
        endpoint: 用户配置的 MCP HTTP 地址。
        address: DNS 解析或 IP 字面量对应的目标地址。
    """
    host = _normalized_mcp_host(endpoint.host)
    if host in _METADATA_HOSTS or str(address) in _METADATA_HOSTS:
        return True
    return address.is_link_local or address.is_multicast or address.is_unspecified


async def _discovery_address(endpoint: httpx.URL) -> str:
    """解析并校验 MCP 地址，阻断云元数据和明显受限目标。

    Args:
        endpoint: 用户配置或服务端配置中的 HTTP 地址。

    Raises:
        HTTPException: 未解析到地址或任一路由命中云元数据及受限地址时返回 422。
    """
    port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
    entries = await asyncio.get_running_loop().getaddrinfo(endpoint.host, port, type=socket.SOCK_STREAM)
    addresses = [_validated_ip_address(entry[4][0]) for entry in entries]
    if not addresses:
        raise HTTPException(422, "MCP 服务地址未解析到可用的 IP。")
    if any(_mcp_address_restricted(endpoint, address) for address in addresses):
        raise HTTPException(422, "MCP 服务地址指向云元数据或受限目标，已拒绝连接。")
    return str(addresses[0])

async def _discover_tools(payload: McpToolsRequest) -> list[McpToolResponse]:
    """用已保存的连接配置读取 MCP 工具元数据。

    Args:
        payload: 待读取的单个 MCP 服务配置。
    """
    middleware = MCPMiddleware()
    server = middleware.normalize_mcp_server_config(payload.server)
    transport = str(server.get("type", "stdio" if "command" in server else "streamable-http")).strip().lower()
    if transport == "stdio":
        global_state = await get_mcp_config_store().load()
        defaults = middleware.normalize_mcp_config(global_state["configuration"])["mcpServers"]
        configured = defaults.get(payload.name)
        if not configured or configured != server:
            raise HTTPException(422, "stdio 服务需在服务端 MCP_CONFIG 配置后才能查看工具。")
        async with StreamableHttpMCPClient.from_server_config(payload.name, configured) as client:
            tools = await client.list_tools()
    elif transport in {"sse", "http", "streamablehttp", "streamable-http", "streamable_http"}:
        raw_url = server.get("url")
        if not isinstance(raw_url, str):
            raise HTTPException(422, "请检查 MCP 服务的 HTTP 地址。")
        endpoint = httpx.URL(raw_url)
        if endpoint.scheme not in {"http", "https"} or not endpoint.host or endpoint.userinfo:
            raise HTTPException(422, "请填写有效的 HTTP 或 HTTPS 服务地址。")
        try:
            verify_ssl = resolve_mcp_verify_ssl(server)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        address = await _discovery_address(endpoint)
        raw_headers = server.get("headers")
        headers = {
            name: value for name, value in (raw_headers.items() if isinstance(raw_headers, dict) else ())
            if name.lower() not in _BLOCKED_HEADERS and isinstance(value, str)
        }

        def make_client(**kwargs: Any) -> httpx2.AsyncClient:
            """构造固定连接目标且禁止跟随重定向的 HTTP 客户端。

            Args:
                kwargs: MCP SSE 客户端传入的请求参数。
            """
            return httpx2.AsyncClient(
                transport=_DiscoveryTransport(endpoint, address, verify_ssl=verify_ssl), trust_env=False, **kwargs
            )

        server_for_discovery = {**server, "headers": headers}
        async with StreamableHttpMCPClient.from_server_config(
            payload.name,
            server_for_discovery,
            http_client_factory=make_client,
        ) as client:
            tools = await client.list_tools()
    else:
        raise HTTPException(422, "此 MCP 传输方式不支持工具预览。")

    return [
        McpToolResponse(name=tool.name, description=tool.description or "", input_schema=tool.input_schema)
        for tool in tools
    ]


def _normalize_global_config(configuration: dict[str, Any]) -> dict[str, Any]:
    """校验并规范化管理员提交的 MCP 配置。

    Args:
        configuration: 包含 mcpServers 的原始配置。
    """
    try:
        normalized = MCPMiddleware().normalize_mcp_config(configuration)
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    servers = normalized.get("mcpServers")
    if not isinstance(servers, dict):
        raise HTTPException(422, "MCP 配置必须包含 mcpServers 对象。")
    return normalized


@router.get("/config", response_model=McpGlobalConfigResponse,
            dependencies=[Depends(require_permission("/agent/tools/mcp", "manage"))])
async def get_global_mcp_config() -> McpGlobalConfigResponse:
    """读取面向全体用户生效的 MCP 配置。"""
    state = await get_mcp_config_store().load()
    return McpGlobalConfigResponse.model_validate(state)


@router.put("/config", response_model=McpGlobalConfigResponse,
            dependencies=[Depends(require_permission("/agent/tools/mcp", "manage"))])
async def update_global_mcp_config(payload: McpGlobalConfigUpdateRequest) -> McpGlobalConfigResponse:
    """保存全局 MCP 配置，修改后下一次智能体运行生效。

    Args:
        payload: 带并发版本的总开关和服务配置。
    """
    configuration = _normalize_global_config(payload.configuration)
    try:
        state = await get_mcp_config_store().save(
            enabled=payload.enabled,
            configuration=configuration,
            expected_revision=payload.expected_revision,
        )
    except McpGlobalConfigChangedError as exc:
        raise HTTPException(409, "MCP 配置已被其他管理员修改，请刷新后重试。") from exc
    return McpGlobalConfigResponse.model_validate(state)


@router.post("/tools", response_model=list[McpToolResponse], dependencies=[Depends(require_permission("/agent/tools/mcp", "manage"))])
async def inspect_mcp_tools(payload: McpToolsRequest) -> list[McpToolResponse]:
    """查询单个 MCP 服务公开的工具清单。

    Args:
        payload: 当前服务的保存配置。
    """
    try:
        async with asyncio.timeout(MCP_SERVER_LOAD_TIMEOUT_SECONDS):
            return await _discover_tools(payload)
    except TimeoutError as exc:
        from loguru import logger

        logger.opt(exception=exc).warning("MCP 工具清单读取超时")
        raise HTTPException(504, "读取工具清单超时，请检查服务地址后重试。") from exc
    except HTTPException:
        raise
    except Exception as exc:
        from loguru import logger

        logger.opt(exception=exc).error("MCP 工具清单读取失败")
        raise HTTPException(502, "无法读取工具清单，请检查服务地址、传输方式和请求头。") from exc
