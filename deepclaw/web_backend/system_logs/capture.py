"""在 ASGI 边界采集有界、脱敏的 API 日志。"""

import json
import re
import sys
import traceback
from contextvars import ContextVar
from time import perf_counter
from urllib.parse import parse_qs
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from deepclaw.web_backend.system_logs.store import LOG_PATH, BusinessModule, SystemLog

TRACE_ID: ContextVar[str | None] = ContextVar("system_log_trace_id", default=None)
CAPTURE_LIMIT = 8192
MASKED = "[已省略]"
SAFE_VALUES = {
    "action", "code", "extension", "format", "limit", "offset", "page", "page_size",
    "start_line", "status", "success", "total", "total_lines", "next_offset", "next_start_line",
    "active", "enabled", "favorite", "scope", "verify_ssl", "role", "transport", "type",
}
PRIVATE_KEYS = re.compile(
    r"passw|passwd|secret|credential|auth|cookie|token|key|header|signature|prompt|"
    r"content|message|text|document|file_name|filename|url|email|phone|username|query|input",
    re.I,
)
SAFE_NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_.-]{0,47}")
SAFE_VALUE = re.compile(r"[a-zA-Z0-9_.-]{1,24}")
SECRET_TEXT = re.compile(
    r"\b(?:Bearer|Basic)\s+[^\s,;]+|[a-z][a-z0-9+.-]*://[^\s<>]+|"
    r"(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|signature)\s*['\"]?\s*[:=]\s*"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s,;}]+)|"
    r"\b(?:sk-|bmk_)[a-zA-Z0-9_-]+",
    re.I,
)


def sanitize_payload(value: object, key: str = "", depth: int = 0) -> object:
    """保留 JSON 结构与诊断字段，限制深度和元素数。

    Args:
        value: 解码后的 JSON 或查询参数。
        key: 当前字段名。
        depth: 当前嵌套深度。
    """
    if depth > 5 or PRIVATE_KEYS.search(key):
        return MASKED
    if isinstance(value, dict):
        result = {}
        for raw_key, item in list(value.items())[:30]:
            if SAFE_NAME.fullmatch(raw_key):
                result[raw_key] = sanitize_payload(item, raw_key, depth + 1)
        if len(value) > 30:
            result["_truncated"] = True
        return result
    if isinstance(value, list):
        return [sanitize_payload(item, key, depth + 1) for item in value[:12]]
    if isinstance(value, bool) or value is None:
        return value
    if key.lower() in SAFE_VALUES and (
        isinstance(value, (int, float)) or isinstance(value, str) and SAFE_VALUE.fullmatch(value)
    ):
        return value
    # 未知字段可能是个人信息、凭据或业务正文。仅保留字段名。
    return MASKED


def business_module_for_path(path: str) -> BusinessModule:
    """根据 API 路径判断日志所属业务模块。

    Args:
        path: 当前请求路径。
    """
    if path.startswith("/api/agui/"):
        return "chat"
    if path.startswith(("/api/files", "/api/charts")):
        return "files"
    if path.startswith("/api/schedules"):
        return "schedules"
    if path.startswith("/api/mcp"):
        return "mcp"
    if path.startswith("/api/agent/config"):
        return "agent_config"
    if path.startswith("/api/models"):
        return "models"
    if path.startswith("/api/channels"):
        return "channels"
    if path.startswith("/api/devices"):
        return "devices"
    if path.startswith(("/api/auth", "/api/agent/skills", "/api/rag", "/api/system", "/health")):
        return "system"
    return "other"


def business_module_for_logger(module: str) -> BusinessModule:
    """根据 Python 模块路径判断后台日志所属业务模块。

    Args:
        module: Loguru 记录中的模块名。
    """
    if module.startswith(("deepclaw.agents", "deepclaw.web_backend.agent", "deepclaw.web_backend.agui")):
        return "chat"
    if module.startswith("deepclaw.middleware.cron"):
        return "schedules"
    if module.startswith(("deepclaw.middleware.mcp", "deepclaw.web_backend.mcp")):
        return "mcp"
    if module.startswith(("deepclaw.middleware.files", "deepclaw.web_backend.files")):
        return "files"
    if module.startswith(("deepclaw.web_backend.model", "deepclaw.model_config")):
        return "models"
    if module.startswith("deepclaw.web_backend.channels"):
        return "channels"
    if module.startswith("deepclaw.web_backend.devices"):
        return "devices"
    if module.startswith(("deepclaw.middleware.rag", "deepclaw.middleware.nl2sql",
                          "deepclaw.middleware.recommended_questions")):
        return "chat"
    if module.startswith("deepclaw.web_backend.schedules"):
        return "schedules"
    if module.startswith(("deepclaw.web_backend.auth", "deepclaw.web_backend.rbac")):
        return "system"
    if module.startswith("deepclaw.web_backend.knowledge_bases"):
        return "system"
    if module.startswith(("deepclaw.web_backend.system_logs", "deepclaw.web_backend.lifespan",
                          "deepclaw.web_backend.app")):
        return "system"
    if module.startswith("deepclaw.middleware"):
        return "chat"
    return "other"


def _is_json(content_type: str) -> bool:
    """判断媒体类型是否为 JSON。

    Args:
        content_type: HTTP Content-Type。
    """
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type == "application/json" or media_type.endswith("+json")


def _body_summary(buffer: bytearray, size: int, content_type: str, complete: bool) -> dict:
    """生成正文摘要，完整的小型 JSON 才解析字段。

    Args:
        buffer: 已限长的正文采样。
        size: 已观察的字节数。
        content_type: HTTP Content-Type。
        complete: 是否已经读完正文。
    """
    summary: dict = {"bytes": size, "content_type": content_type.split(";", 1)[0][:80], "complete": complete}
    if not complete or not size or size > CAPTURE_LIMIT or not _is_json(content_type):
        return summary
    try:
        summary["json"] = sanitize_payload(json.loads(buffer, parse_constant=lambda _: None))
    except (ValueError, RecursionError):
        summary["json"] = "[无法解析]"
    return summary


def _exception_parts(exc) -> tuple[type[BaseException], BaseException, object | None]:
    """拆分异常实例、Loguru 异常记录或 ``sys.exc_info()`` 三元组。

    Args:
        exc: 异常实例、Loguru 异常记录或 Python 异常三元组。
    """
    if isinstance(exc, tuple) and len(exc) == 3:
        return exc
    trace = exc.traceback if hasattr(exc, "traceback") else exc.__traceback__
    exc_type = exc.type if hasattr(exc, "type") else type(exc)
    value = exc.value if hasattr(exc, "value") else exc
    return exc_type, value, trace


def exception_details(exc) -> dict:
    """记录异常类型、调用位置和脱敏后的完整 traceback。

    Args:
        exc: Python 异常、Loguru 异常记录或 ``sys.exc_info()`` 三元组。
    """
    exc_type, value, trace = _exception_parts(exc)
    raw_message = str(value).split("\n", 1)[0]
    message = SECRET_TEXT.sub(MASKED, raw_message)[:500]
    try:
        formatted = "".join(traceback.format_exception(exc_type, value, trace))
    except Exception:
        formatted = f"{exc_type.__name__}: {raw_message}"
    traceback_text = SECRET_TEXT.sub(MASKED, formatted)[:20_000]
    return {
        "type": exc_type.__name__,
        "message": message,
        "stack": [
            {"file": frame.filename.replace("\\", "/").rsplit("/", 1)[-1], "line": frame.lineno, "function": frame.name}
            for frame in traceback.extract_tb(trace, limit=-24)
        ],
        "traceback": traceback_text,
    }


def current_exception_details() -> dict | None:
    """读取当前 ``except`` 上下文并生成异常详情。

    Args:
        无。
    """
    exception = sys.exc_info()
    return exception_details(exception) if exception[0] is not None else None


class ApiLogMiddleware:
    """旁路观察 ASGI 消息，原样转交请求和响应。"""

    def __init__(self, app: ASGIApp):
        """绑定下游应用。

        Args:
            app: 下游 ASGI 应用。
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """关联请求并在响应结束后提交日志。

        Args:
            scope: ASGI 请求作用域。
            receive: 接收原始消息。
            send: 发送原始消息。
        """
        path = scope.get("path", "")
        business_module = business_module_for_path(path)
        if scope["type"] != "http" or not (path.startswith("/api/") or path == "/health"):
            await self.app(scope, receive, send)
            return
        trace_id = uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace_id
        context = TRACE_ID.set(trace_id)
        started = perf_counter()
        method = scope["method"]
        request_type = Headers(scope=scope).get("content-type", "")
        response_type = ""
        request_buffer, response_buffer = bytearray(), bytearray()
        request_size = response_size = 0
        request_complete = response_complete = False
        status = 500
        exception = None
        # 健康探针和日志读取仍有 trace_id，正常响应无需入库。
        sample_body = path not in {LOG_PATH, "/health", "/api/system/client-errors"} and not path.startswith(
            "/api/system/process-logs"
        )

        async def receive_logged() -> Message:
            """观察应用实际消费的请求，保持读取节奏。"""
            nonlocal request_size, request_complete
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body", b"")
                request_size += len(body)
                request_complete = not message.get("more_body", False)
                if sample_body and request_size <= CAPTURE_LIMIT and _is_json(request_type):
                    request_buffer.extend(body)
            return message

        async def send_logged(message: Message) -> None:
            """观察响应头与正文长度，原样发送 SSE 和下载字节。

            Args:
                message: 下游应用发出的消息。
            """
            nonlocal status, response_type, response_size, response_complete
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Trace-Id"] = trace_id
                response_type = headers.get("content-type", "")
            elif message["type"] == "http.response.body":
                body = message.get("body", b"")
                response_size += len(body)
                if sample_body and response_size <= CAPTURE_LIMIT and _is_json(response_type):
                    response_buffer.extend(body)
            await send(message)
            if message["type"] == "http.response.body":
                response_complete = not message.get("more_body", False)

        try:
            await self.app(scope, receive_logged, send_logged)
        except Exception as exc:
            exception = exception_details(exc)
            raise
        finally:
            try:
                store = getattr(scope["app"].state, "system_log_store", None)
                if store is not None and (sample_body or status >= 400 or exception):
                    route = getattr(scope.get("route"), "path", "[未匹配路由]")
                    raw_query = scope.get("query_string", b"")
                    try:
                        query = parse_qs(raw_query.decode("utf-8", errors="replace"), max_num_fields=60) if len(raw_query) <= CAPTURE_LIMIT else {}
                    except ValueError:
                        query = {}
                    details = {
                        "method": method,
                        "route": route,
                        "status": status,
                        "duration_ms": round((perf_counter() - started) * 1000, 2),
                        "query": sanitize_payload(query),
                        "path_params": sanitize_payload(scope.get("path_params", {})),
                        "request": _body_summary(request_buffer, request_size, request_type, request_complete),
                        "response": _body_summary(response_buffer, response_size, response_type, response_complete),
                    }
                    if exception:
                        details["exception"] = exception
                    level = "ERROR" if status >= 500 or exception else "WARNING" if status >= 400 else "INFO"
                    store.submit(SystemLog(
                        trace_id=trace_id, level=level, source="api", category="access",
                        business_module=business_module,
                        message=f"{method} {route} {status}"[:1200], details=details,
                    ))
                    if status >= 500 or exception:
                        error_details = {key: details[key] for key in ("method", "route", "status", "duration_ms")}
                        if exception:
                            error_details["exception"] = exception
                        store.submit(SystemLog(
                            trace_id=trace_id, level="ERROR", source="api", category="error",
                            business_module=business_module,
                            message=f"HTTP 请求失败 {method} {route} {status}"[:1200], details=error_details,
                        ))
            except Exception:
                # 日志采集故障不得替换业务异常或截断响应。
                pass
            finally:
                TRACE_ID.reset(context)
