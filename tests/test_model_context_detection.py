"""模型上下文窗口自动检测的解析测试。"""

import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from deepclaw.web_backend.model_router import (
    _coerce_context_window,
    _context_window_from_payload,
    _detect_context_window,
    _model_request_headers,
)


def test_coerce_context_window_accepts_numbers_and_token_suffixes() -> None:
    """校验上下文窗口数字和常见字符串格式。

    Args:
        无。
    """
    assert _coerce_context_window(131072) == 131072
    assert _coerce_context_window(131072.0) == 131072
    assert _coerce_context_window("131072") == 131072
    assert _coerce_context_window("128K") == 131072
    assert _coerce_context_window("1m tokens") == 1048576
    assert _coerce_context_window(True) is None
    assert _coerce_context_window(0) is None
    assert _coerce_context_window("unknown") is None


def test_context_window_detects_vllm_and_sglang_model_cards() -> None:
    """校验 vLLM 与 SGLang 的 max_model_len 字段。

    Args:
        无。
    """
    payload = {
        "object": "list",
        "data": [
            {"id": "Qwen3-32B", "object": "model", "max_model_len": 32768},
            {"id": "Qwen3-32B-lora", "object": "model", "max_model_len": None},
        ],
    }
    assert _context_window_from_payload(payload, "Qwen3-32B") == (32768, "max_model_len")


def test_context_window_detects_alias_and_nested_metadata() -> None:
    """校验常见字段别名与嵌套 metadata。

    Args:
        无。
    """
    payload = {"models": [{
        "name": "gateway-model",
        "metadata": {"context_length": "64K tokens"},
    }]}
    assert _context_window_from_payload(payload, "gateway-model") == (65536, "context_length")


def test_context_window_uses_single_card_when_gateway_renames_model() -> None:
    """校验列表只有一个模型卡片时仍能按卡片检测。

    Args:
        无。
    """
    payload = {"data": [{"id": "served-model", "max_input_tokens": 131072}]}
    assert _context_window_from_payload(payload, "configured-alias") == (131072, "max_input_tokens")


def test_context_window_returns_none_when_field_is_missing() -> None:
    """校验只返回 OpenAI 基础字段时不会伪造上下文窗口。

    Args:
        无。
    """
    payload = {"data": [{"id": "model", "object": "model", "owned_by": "vllm"}]}
    assert _context_window_from_payload(payload, "model") is None


def test_context_window_headers_keep_custom_auth_and_add_bearer() -> None:
    """校验请求头合并不会覆盖显式 Authorization。

    Args:
        无。
    """
    assert _model_request_headers({
        "api_key": "secret",
        "request_headers": {"Host": "gateway.example.com"},
    }) == {
        "Host": "gateway.example.com",
        "Authorization": "Bearer secret",
        "Accept": "application/json",
    }
    assert _model_request_headers({
        "api_key": "secret",
        "request_headers": {"Authorization": "Bearer custom"},
    })["Authorization"] == "Bearer custom"


def test_context_window_detection_fetches_models_endpoint() -> None:
    """校验检测会实际请求 /models 并携带认证头。

    Args:
        无。
    """
    observed_headers = {}

    class Handler(BaseHTTPRequestHandler):
        """返回本地模拟模型列表的测试 HTTP 处理器。"""

        def do_GET(self) -> None:
            """响应一次模型列表请求。

            Args:
                无。
            """
            observed_headers.update(self.headers)
            body = json.dumps({
                "object": "list",
                "data": [{"id": "local-model", "max_model_len": 32768}],
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """关闭测试服务器的访问日志。

            Args:
                format: 原始日志格式。
                args: 日志参数。
            """
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = asyncio.run(_detect_context_window({
            "name": "local-model",
            "api_base": f"http://127.0.0.1:{server.server_port}/v1",
            "api_key": "secret",
            "request_headers": {"X-Test": "yes"},
        }))
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    assert result.ok is True
    assert result.context_window == 32768
    assert result.source == "max_model_len"
    assert observed_headers["Authorization"] == "Bearer secret"
    assert observed_headers["X-Test"] == "yes"
