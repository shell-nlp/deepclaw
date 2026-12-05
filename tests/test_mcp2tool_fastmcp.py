import asyncio
import json
import threading

import pytest
import uvicorn
from fastmcp import Client, Context, FastMCP
from langchain_core.tools import ToolException

from mcp2tool.fastmcp_to_langchain import StreamableHttpMCPClient, load_langchain_tools_from_session


def test_fastmcp_client_preserves_meta_progress_and_structured_content():
    """验证 FastMCP 后端会透传 _meta、进度和结构化结果。

    Args:
        无。
    """
    server = FastMCP("测试服务")

    @server.tool()
    async def inspect_context(text: str, ctx: Context) -> dict[str, object]:
        """返回调用上下文信息并发送进度。

        Args:
            text: 待回显文本。
            ctx: FastMCP 请求上下文。
        """
        await ctx.report_progress(1, 2, "处理中")
        meta = ctx.request_context.meta or {}
        await ctx.report_progress(2, 2, "完成")
        return {"text": text, "user_id": meta.get("userId")}

    async def run_test():
        """执行异步测试流程。

        Args:
            无。
        """
        progress_events = []

        async def on_progress(progress: float, total: float | None, message: str | None):
            """记录进度回调。

            Args:
                progress: 当前进度。
                total: 总进度。
                message: 状态说明。
            """
            progress_events.append((progress, total, message))

        async with Client(server) as client:
            tools = await load_langchain_tools_from_session(client, server_name="test")
            result = await tools[0].coroutine(
                text="hello",
                config={
                    "metadata": {
                        "mcp_meta": {"userId": "user-1"},
                        "mcp_progress_callback": on_progress,
                    }
                },
            )
            return result, progress_events

    result, progress_events = asyncio.run(run_test())
    content, artifact = result
    assert json.loads(content) == {"text": "hello", "user_id": "user-1"}
    assert artifact["structured_content"] == {"text": "hello", "user_id": "user-1"}
    assert progress_events == [(1.0, 2.0, "处理中"), (2.0, 2.0, "完成")]


def test_fastmcp_client_preserves_tool_error_semantics():
    """验证 FastMCP 工具错误仍转换为 LangChain ToolException。

    Args:
        无。
    """
    server = FastMCP("错误测试服务")

    @server.tool()
    def fail() -> str:
        """返回固定错误。"""
        raise ValueError("boom")

    async def run_test():
        """执行异步错误断言。

        Args:
            无。
        """
        async with Client(server) as client:
            tools = await load_langchain_tools_from_session(client, server_name="test")
            with pytest.raises(ToolException):
                await tools[0].ainvoke({})

    asyncio.run(run_test())


def test_streamable_http_transport_preserves_meta_and_progress(free_tcp_port):
    """验证 Streamable HTTP 适配会透传 _meta 并接收进度通知。

    Args:
        free_tcp_port: 供本地 MCP 服务使用的端口。
    """
    server = FastMCP("HTTP 测试服务")

    @server.tool()
    async def inspect_context(text: str, ctx: Context) -> dict[str, object]:
        """返回 HTTP 调用上下文信息并发送进度。

        Args:
            text: 待回显文本。
            ctx: FastMCP 请求上下文。
        """
        meta = ctx.request_context.meta or {}
        await ctx.report_progress(1, 1, "完成")
        await asyncio.sleep(0.05)
        return {"text": text, "user_id": meta.get("userId")}

    upstream = uvicorn.Server(uvicorn.Config(
        server.http_app(),
        host="127.0.0.1",
        port=free_tcp_port,
        log_level="error",
    ))
    started = threading.Event()
    original_startup = upstream.startup

    async def startup(sockets=None):
        """在测试服务监听后通知测试线程。

        Args:
            sockets: Uvicorn 提供的监听套接字。
        """
        await original_startup(sockets)
        started.set()

    upstream.startup = startup
    worker = threading.Thread(target=upstream.run, daemon=True)
    worker.start()
    try:
        assert started.wait(timeout=5)

        async def run_test():
            """执行 HTTP 异步调用并读取结果。

            Args:
                无。
            """
            events = []

            async def on_progress(progress: float, total: float | None, message: str | None):
                """记录 HTTP 进度回调。

                Args:
                    progress: 当前进度。
                    total: 总进度。
                    message: 状态说明。
                """
                events.append((progress, total, message))

            config = {
                "type": "streamable-http",
                "url": f"http://127.0.0.1:{free_tcp_port}/mcp",
            }
            async with StreamableHttpMCPClient.from_server_config("http", config) as client:
                tools = await client.load_langchain_tools()
                result = await tools[0].coroutine(
                    text="hello",
                    config={
                        "metadata": {
                            "mcp_meta": {"userId": "http-user"},
                            "mcp_progress_callback": on_progress,
                        }
                    },
                )
                return result, events

        (content, artifact), events = asyncio.run(run_test())
        assert json.loads(content) == {"text": "hello", "user_id": "http-user"}
        assert artifact["structured_content"] == {"text": "hello", "user_id": "http-user"}
        assert events == [(1.0, 1.0, "完成")]
    finally:
        upstream.should_exit = True
        worker.join(timeout=5)
