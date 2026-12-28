import asyncio
import re
import time
from urllib.parse import urlparse

import httpx

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from openai import APIConnectionError, APIStatusError, APITimeoutError

from deepclaw.model_config import (
    DEFAULT_CHAT_UPSTREAM_FORMAT,
    DEFAULT_STRUCTURED_OUTPUT_FORMAT,
    KEYLESS_API_KEY,
    ReasoningEffort,
    _new_model,
    public_model,
)
from deepclaw.web_backend.auth.dependencies import CurrentActor
from deepclaw.web_backend.auth.rbac import require_permission
from deepclaw.utils.model_factory import ENABLE_THINKING_EXTRA_BODY, chat_gateway_options
from deepclaw.web_backend.model_store import ModelCatalogChangedError, get_model_catalog_store
from deepclaw.web_backend.model_schemas import (
    ModelActivateRequest,
    ModelCatalogResponse,
    ModelContextWindowDetectionResponse,
    ModelCreateRequest,
    ModelDraftTestRequest,
    ModelHeaderRequest,
    ModelHeadersResponse,
    ModelItemResponse,
    ModelReasoningDetectionResponse,
    ModelSecretResponse,
    ModelTestResponse,
    ModelUpdateRequest,
)

async def _save_model_catalog(state: dict) -> None:
    """将目录修改提交到数据库。

    Args:
        state: 携带读取版本的模型目录。
    """
    try:
        await get_model_catalog_store().save(state)
    except ModelCatalogChangedError as exc:
        raise HTTPException(status_code=409, detail="模型目录已更新，请刷新后重试。") from exc


router = APIRouter(prefix="/api/models", tags=["models"])
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
HOST_HEADER_VALUE = re.compile(r"(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:.]+\])(?::[0-9]{1,5})?")
RESERVED_HEADERS = {
    "connection", "content-length", "expect", "keep-alive",
    "proxy-authorization", "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade",
}


def _find_model(state: dict, model_id: str) -> dict:
    """查找模型记录，不存在时返回 404。

    Args:
        state: 模型目录。
        model_id: 模型标识。
    """
    model = next((item for item in state.get("models", []) if item.get("id") == model_id), None)
    if model is None:
        raise HTTPException(status_code=404, detail="模型不存在。")
    return model


def _resolve_headers(rows: list[ModelHeaderRequest] | None, saved: dict[str, str]) -> dict[str, str]:
    """校验并合并编辑表单中的请求头。

    Args:
        rows: 表单中的请求头，省略时保留原配置。
        saved: 已保存的请求头。
    """
    if rows is None:
        return saved
    if len(rows) > 32:
        raise HTTPException(status_code=422, detail="最多可设置 32 条请求头。")
    previous = {name.lower(): value for name, value in saved.items()}
    seen: set[str] = set()
    headers = {}
    for index, row in enumerate(rows, start=1):
        name = row.name.strip()
        key = name.lower()
        value = previous.get(key) if row.value is None else row.value.strip(" \t")
        if not HEADER_NAME.fullmatch(name) or len(name) > 128:
            raise HTTPException(status_code=422, detail=f"第 {index} 条请求头名称格式无效，请填写名称，例如 Host。")
        if key in RESERVED_HEADERS:
            raise HTTPException(status_code=422, detail=f"第 {index} 条请求头 {name} 由 HTTP 客户端管理，请删除这一行。")
        if key in seen:
            raise HTTPException(status_code=422, detail=f"第 {index} 条请求头名称重复。")
        if key == "host":
            try:
                valid_host = bool(value and HOST_HEADER_VALUE.fullmatch(value))
                if valid_host:
                    parsed = urlparse(f"//{value}")
                    port = parsed.port
                    valid_host = bool(parsed.hostname and (port is None or port > 0))
            except ValueError:
                valid_host = False
            if not valid_host:
                raise HTTPException(
                    status_code=422,
                    detail=f"第 {index} 条 Host 请求头仅填写域名或 IP，可带端口，例如 gateway.example.com:8080。",
                )
        elif not value or len(value) > 8192 or not re.fullmatch(r"[\x20-\x7e\t]+", value):
            raise HTTPException(status_code=422, detail=f"第 {index} 条请求头需要有效的 ASCII 值。")
        seen.add(key)
        headers[name.title()] = value
    return headers


def _catalog_response(state: dict) -> ModelCatalogResponse:
    """构造按用途分组的模型目录响应。

    Args:
        state: 当前模型目录状态。

    Returns:
        ModelCatalogResponse: 脱敏后的模型目录。
    """
    models = state.get("models", [])
    chat_active = state.get("active_chat_model_id")
    embedding_active = state.get("active_embedding_model_id")
    chat_models = [public_model(model, chat_active) for model in models if model.get("type") == "chat"]
    embedding_models = [public_model(model, embedding_active) for model in models if model.get("type") == "embedding"]
    return ModelCatalogResponse(
        chat_models=[ModelItemResponse(**model) for model in chat_models],
        embedding_models=[ModelItemResponse(**model) for model in embedding_models],
        active_chat_model_id=chat_active,
        active_embedding_model_id=embedding_active,
    )


def _validate_api_base(api_base: str) -> str:
    """校验并标准化 OpenAI 兼容接口地址。

    Args:
        api_base: 待校验地址。

    Returns:
        去掉末尾斜杠的地址。

    Raises:
        HTTPException: 地址不是合法 HTTP(S) URL 时抛出。
    """
    normalized = api_base.strip().rstrip("/")
    try:
        parsed = urlparse(normalized)
        valid = parsed.scheme in {"http", "https"} and parsed.hostname and not (
            parsed.username is not None or parsed.query or parsed.fragment
        )
        _ = parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(status_code=422, detail="API 地址必须是合法的 http 或 https URL。")
    return normalized


async def _reset_runtime(http_request: Request) -> None:
    """清理应用中的智能体缓存，使活动模型立即生效。

    Args:
        http_request: 当前 HTTP 请求。
    """
    from deepclaw.tools import retriever

    retriever.default_retriever = None
    runtime_cache = getattr(http_request.app.state, "agent_runtime_cache", None)
    if runtime_cache is not None:
        await runtime_cache.close()


@router.get("/catalog", response_model=ModelCatalogResponse, summary="查询模型目录")
async def get_model_catalog(
    actor: CurrentActor = Depends(require_permission("/api/models/catalog", "read")),
) -> ModelCatalogResponse:
    """返回大模型与语义模型目录。"""
    return _catalog_response((await get_model_catalog_store().load()))


@router.post("", response_model=ModelCatalogResponse, summary="新建模型")
async def create_model(
    request: ModelCreateRequest,
    http_request: Request,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelCatalogResponse:
    """新建模型并在该类型尚无活动模型时自动启用。"""
    api_base = _validate_api_base(request.api_base)
    state = await get_model_catalog_store().load()
    model = _new_model(
        request.type,
        request.name,
        request.provider,
        api_base,
        request.api_key or "",
        request.context_window or 128_000,
    )
    model["request_headers"] = _resolve_headers(request.request_headers, {})
    if request.type == "chat":
        model["upstream_format"] = request.upstream_format or DEFAULT_CHAT_UPSTREAM_FORMAT
        model["structured_output_format"] = request.structured_output_format or DEFAULT_STRUCTURED_OUTPUT_FORMAT
        model["reasoning_efforts"] = list(dict.fromkeys(request.reasoning_efforts or []))
    state.setdefault("models", []).append(model)
    active_key = "active_chat_model_id" if request.type == "chat" else "active_embedding_model_id"
    if not state.get(active_key):
        state[active_key] = model["id"]
    await _save_model_catalog(state)
    await _reset_runtime(http_request)
    return _catalog_response(state)


@router.post("/{model_id}/test", response_model=ModelTestResponse, summary="测试模型")
async def test_model(
    model_id: str,
    actor: CurrentActor = Depends(require_permission("/api/models", "read")),
) -> ModelTestResponse:
    """调用一次模型服务，验证地址、密钥和模型名称。

    Args:
        model_id: 待测试的模型 ID。
        actor: 当前管理员主体。

    Returns:
        ModelTestResponse: 连通性、耗时和语义向量维度结果。
    """
    return await _probe_model(_find_model((await get_model_catalog_store().load()), model_id))


async def _resolve_draft_model(request: ModelDraftTestRequest) -> dict:
    """把编辑表单和已保存凭据合并成待测试模型配置。

    Args:
        request: 当前表单及可选的原模型标识。

    Returns:
        可供模型探测使用的完整配置。
    """
    saved = _find_model((await get_model_catalog_store().load()), request.model_id) if request.model_id else {}
    if saved and saved["type"] != request.type:
        raise HTTPException(status_code=422, detail="模型类型与原配置不符。")
    return {
        "type": request.type,
        "name": request.name.strip(),
        "api_base": _validate_api_base(request.api_base),
        "api_key": (request.api_key or "").strip() or saved.get("api_key", ""),
        "request_headers": _resolve_headers(request.request_headers, saved.get("request_headers", {})),
        "upstream_format": request.upstream_format or saved.get("upstream_format"),
        "structured_output_format": (
            request.structured_output_format
            or saved.get("structured_output_format")
            or DEFAULT_STRUCTURED_OUTPUT_FORMAT
        ),
    }


@router.post(
    "/detect-context-window",
    response_model=ModelContextWindowDetectionResponse,
    summary="自动检测模型上下文窗口",
)
async def detect_context_window(
    request: ModelDraftTestRequest,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelContextWindowDetectionResponse:
    """读取当前表单模型的 /models 元数据并检测上下文窗口。

    Args:
        request: 当前表单及可选的原模型标识。
        actor: 具备模型写权限的用户。

    Returns:
        ModelContextWindowDetectionResponse: 检测到的窗口、字段来源和耗时。
    """
    if request.type != "chat":
        raise HTTPException(status_code=422, detail="只有大模型支持上下文窗口检测。")
    return await _detect_context_window(await _resolve_draft_model(request))


@router.post("/test-draft", response_model=ModelTestResponse, summary="测试当前表单配置")
async def test_model_draft(
    request: ModelDraftTestRequest,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelTestResponse:
    """直接试连表单配置，复用未修改的已保存凭据。

    Args:
        request: 当前表单及可选的原模型标识。
        actor: 具备模型写权限的用户。
    """
    return await _probe_model(await _resolve_draft_model(request))


@router.post(
    "/detect-reasoning-efforts",
    response_model=ModelReasoningDetectionResponse,
    summary="自动检测模型支持的推理等级",
)
async def detect_reasoning_efforts(
    request: ModelDraftTestRequest,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelReasoningDetectionResponse:
    """探测当前表单模型支持的推理等级。

    Args:
        request: 当前表单及可选的原模型标识。
        actor: 具备模型写权限的用户。

    Returns:
        ModelReasoningDetectionResponse: 支持的等级、耗时和可读结果。
    """
    if request.type != "chat":
        raise HTTPException(status_code=422, detail="只有大模型支持推理等级检测。")
    return await _detect_reasoning_efforts(await _resolve_draft_model(request))


@router.post("/{model_id}/reveal-key", response_model=ModelSecretResponse, summary="查看模型密钥")
async def reveal_model_key(
    model_id: str,
    response: Response,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelSecretResponse:
    """仅在有模型写权限的用户主动查看时返回密钥。

    Args:
        model_id: 模型标识。
        response: 禁止缓存的 HTTP 响应。
        actor: 具备模型写权限的用户。
    """
    response.headers["Cache-Control"] = "no-store"
    model = _find_model((await get_model_catalog_store().load()), model_id)
    return ModelSecretResponse(api_key=model.get("api_key", ""))


@router.get("/{model_id}/headers", response_model=ModelHeadersResponse, summary="查看模型请求头")
async def get_model_headers(
    model_id: str,
    response: Response,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelHeadersResponse:
    """返回有模型写权限的用户正在编辑的模型请求头。

    Args:
        model_id: 模型标识。
        response: 禁止缓存的 HTTP 响应。
        actor: 具备模型写权限的用户。
    """
    response.headers["Cache-Control"] = "no-store"
    model = _find_model((await get_model_catalog_store().load()), model_id)
    return ModelHeadersResponse(request_headers=model.get("request_headers", {}))


REASONING_EFFORT_CANDIDATES: tuple[ReasoningEffort, ...] = (
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
)


def _api_error_message(exc: APIStatusError) -> str:
    """从 OpenAI 兼容错误中提取上游返回的说明。

    Args:
        exc: 上游返回的 HTTP 状态错误。

    Returns:
        供判断和展示的错误文本。
    """
    body = exc.body
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if body.get("message"):
            return str(body["message"])
    return str(exc).strip()


def _is_reasoning_effort_rejection(exc: APIStatusError) -> bool:
    """判断 HTTP 参数错误是否明确由推理等级不受支持导致。

    Args:
        exc: 上游返回的 HTTP 状态错误。

    Returns:
        错误正文是否指向推理等级能力。
    """
    if exc.status_code not in {400, 422}:
        return False
    message = _api_error_message(exc).lower()
    return "reasoning effort" in message or "reasoning_effort" in message


async def _probe_reasoning_effort(model: dict, effort: ReasoningEffort) -> tuple[ReasoningEffort, bool, str]:
    """验证一个推理等级，并区分能力不支持与其他请求错误。

    Args:
        model: 完整聊天模型配置。
        effort: 待验证的推理等级。

    Returns:
        推理等级、是否支持以及不支持时的上游说明。
    """
    from langchain_openai import ChatOpenAI

    options = {
        "model": model["name"],
        "base_url": model["api_base"],
        "api_key": model.get("api_key") or KEYLESS_API_KEY,
        "default_headers": model.get("request_headers", {}),
        "timeout": 15,
        "max_retries": 0,
        "max_tokens": 1,
        "reasoning_effort": effort,
        "extra_body": (
            ENABLE_THINKING_EXTRA_BODY.copy()
            if model.get("upstream_format") != "responses"
            else {}
        ),
        "use_responses_api": model.get("upstream_format") == "responses",
        **chat_gateway_options(model.get("request_headers", {})),
    }
    try:
        await ChatOpenAI(**options).ainvoke("请只回复 OK")
        return effort, True, ""
    except APIStatusError as exc:
        if _is_reasoning_effort_rejection(exc):
            return effort, False, _api_error_message(exc)
        raise


async def _detect_reasoning_efforts(model: dict) -> ModelReasoningDetectionResponse:
    """并发探测固定推理等级，并返回模型接受的集合。

    Args:
        model: 完整聊天模型配置。

    Returns:
        ModelReasoningDetectionResponse: 探测结果与耗时。
    """
    started = time.perf_counter()
    semaphore = asyncio.Semaphore(3)

    async def probe_with_limit(effort: ReasoningEffort) -> tuple[ReasoningEffort, bool, str]:
        """在有限并发内验证一个等级。

        Args:
            effort: 待验证的推理等级。

        Returns:
            单档探测结果。
        """
        async with semaphore:
            return await _probe_reasoning_effort(model, effort)

    results = await asyncio.gather(
        *(probe_with_limit(effort) for effort in REASONING_EFFORT_CANDIDATES),
        return_exceptions=True,
    )
    latency_ms = max(1, round((time.perf_counter() - started) * 1000))
    for result in results:
        if not isinstance(result, Exception):
            continue
        if isinstance(result, APITimeoutError):
            detail = "推理等级检测超时，请稍后重试。"
        elif isinstance(result, APIConnectionError):
            detail = "无法连接模型服务，请检查地址和网络。"
        elif isinstance(result, APIStatusError):
            detail = f"检测被模型服务拒绝，HTTP {result.status_code}：{_api_error_message(result)[:160]}"
        else:
            detail = "推理等级检测失败，请检查模型配置。"
        return ModelReasoningDetectionResponse(ok=False, message=detail, latency_ms=latency_ms)

    supported = [result[0] for result in results if isinstance(result, tuple) and result[1]]
    if supported:
        message = f"检测到 {len(supported)} 个可用推理等级。"
    else:
        message = "未检测到可单独选择的推理等级，可留空并使用开启或关闭。"
    return ModelReasoningDetectionResponse(
        ok=True,
        supported_efforts=supported,
        message=message,
        latency_ms=latency_ms,
    )


CONTEXT_WINDOW_FIELDS = (
    "max_model_len",
    "context_length",
    "context_window",
    "max_context_length",
    "max_input_tokens",
    "input_token_limit",
)
CONTEXT_WINDOW_CONTAINERS = ("metadata", "model_metadata", "model_info")
CONTEXT_WINDOW_VALUE = re.compile(
    r"^\s*(?P<number>\d+(?:\.\d+)?)\s*(?P<suffix>[kKmM])?\s*(?:tokens?)?\s*$"
)


def _coerce_context_window(value: object) -> int | None:
    """把上游返回的上下文长度值转换为整数。

    Args:
        value: 上游 models 响应中的字段值。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    elif isinstance(value, str):
        match = CONTEXT_WINDOW_VALUE.fullmatch(value)
        if match is None:
            return None
        multiplier = {"k": 1024, "m": 1024 * 1024}.get(
            (match.group("suffix") or "").lower(), 1
        )
        number = int(float(match.group("number")) * multiplier)
    else:
        return None
    return number if 1 <= number <= 10_000_000 else None


def _context_window_from_mapping(mapping: dict) -> tuple[int, str] | None:
    """从一个模型卡片或嵌套对象中读取上下文窗口字段。

    Args:
        mapping: 模型卡片或其元数据对象。
    """
    for field in CONTEXT_WINDOW_FIELDS:
        if field not in mapping:
            continue
        value = _coerce_context_window(mapping[field])
        if value is not None:
            return value, field
    return None


def _context_window_from_card(card: dict) -> tuple[int, str] | None:
    """从模型卡片及其常见元数据容器中读取上下文窗口。

    Args:
        card: `/models` 响应中的单个模型卡片。
    """
    direct = _context_window_from_mapping(card)
    if direct is not None:
        return direct
    for key in CONTEXT_WINDOW_CONTAINERS:
        nested = card.get(key)
        if isinstance(nested, dict):
            found = _context_window_from_mapping(nested)
            if found is not None:
                return found
    return None


def _model_cards(payload: object) -> list[dict]:
    """从 /models 的常见响应结构中取出模型卡片列表。

    Args:
        payload: 上游返回的 JSON 数据。
    """
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("data", "models", "items"):
        cards = payload.get(key)
        if isinstance(cards, list):
            return [item for item in cards if isinstance(item, dict)]
    return []


def _select_model_card(cards: list[dict], model_name: str) -> dict | None:
    """按模型名称选择卡片，只有一个候选时允许直接采用。

    Args:
        cards: 模型卡片列表。
        model_name: 当前表单或目录中的模型名称。
    """
    for card in cards:
        identifier = card.get("id") or card.get("model") or card.get("name")
        if identifier == model_name:
            return card
    return cards[0] if len(cards) == 1 else None


def _context_window_from_payload(payload: object, model_name: str) -> tuple[int, str] | None:
    """从 /models 响应中解析指定模型的上下文窗口。

    Args:
        payload: 上游返回的 JSON 数据。
        model_name: 当前表单或目录中的模型名称。
    """
    card = _select_model_card(_model_cards(payload), model_name)
    return _context_window_from_card(card) if card is not None else None


def _model_request_headers(model: dict) -> dict[str, str]:
    """构造读取模型列表所需的请求头。

    Args:
        model: 包含 API 地址、密钥和自定义请求头的模型配置。
    """
    headers = {str(name): str(value) for name, value in model.get("request_headers", {}).items()}
    if not any(name.lower() == "authorization" for name in headers) and model.get("api_key"):
        headers["Authorization"] = f"Bearer {model['api_key']}"
    headers.setdefault("Accept", "application/json")
    return headers


async def _detect_context_window(model: dict) -> ModelContextWindowDetectionResponse:
    """查询 OpenAI 兼容 /models 接口并解析上下文窗口字段。

    Args:
        model: 完整聊天模型配置。
    """
    started = time.perf_counter()
    url = f"{model['api_base'].rstrip('/')}/models"
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            response = await client.get(url, headers=_model_request_headers(model))
        latency_ms = max(1, round((time.perf_counter() - started) * 1000))
        if response.status_code >= 400:
            detail = " ".join(response.text.split())[:160]
            suffix = f"：{detail}" if detail else ""
            return ModelContextWindowDetectionResponse(
                ok=False,
                message=f"读取模型列表被拒绝，HTTP {response.status_code}{suffix}",
                latency_ms=latency_ms,
            )
        try:
            payload = response.json()
        except ValueError:
            return ModelContextWindowDetectionResponse(
                ok=False,
                message="模型列表返回的不是有效 JSON。",
                latency_ms=latency_ms,
            )
        found = _context_window_from_payload(payload, model["name"])
        if found is None:
            cards = _model_cards(payload)
            card = _select_model_card(cards, model["name"])
            message = (
                f"模型列表中没有找到 {model['name']}，请确认模型名称。"
                if card is None and len(cards) > 1
                else "模型列表未返回上下文长度字段，请手工填写。"
            )
            return ModelContextWindowDetectionResponse(
                ok=False,
                message=message,
                latency_ms=latency_ms,
            )
        context_window, source = found
        return ModelContextWindowDetectionResponse(
            ok=True,
            context_window=context_window,
            source=source,
            message=f"已从 {source} 检测到上下文窗口 {context_window}。",
            latency_ms=latency_ms,
        )
    except httpx.TimeoutException:
        detail = "读取模型列表超时，请检查 API 地址和网络。"
    except httpx.ConnectError:
        detail = "无法连接模型服务，请检查地址和网络。"
    except httpx.HTTPError:
        detail = "读取模型列表失败，请检查模型配置。"
    latency_ms = max(1, round((time.perf_counter() - started) * 1000))
    return ModelContextWindowDetectionResponse(ok=False, message=detail, latency_ms=latency_ms)


async def _probe_model(model: dict) -> ModelTestResponse:
    """验证上游模型是否能完成一次短请求，并返回耗时。

    Args:
        model: 包含目标地址、模型与凭据的配置。
    """
    started = time.perf_counter()
    options = {
        "model": model["name"],
        "base_url": model["api_base"],
        "api_key": model.get("api_key") or KEYLESS_API_KEY,
        "default_headers": model.get("request_headers", {}),
        "timeout": 20,
        "max_retries": 0,
    }
    try:
        if model.get("type") == "chat":
            from langchain_openai import ChatOpenAI
            await ChatOpenAI(
                **options, use_responses_api=model.get("upstream_format") == "responses",
                **chat_gateway_options(options["default_headers"]),
            ).ainvoke("请只回复 OK")
            result_message = "模型可用"
            dimension = None
        else:
            from langchain_openai import OpenAIEmbeddings
            vector = await OpenAIEmbeddings(**options, check_embedding_ctx_length=False).aembed_query("DeepClaw 模型连通性测试")
            result_message = "连接成功，已生成语义向量"
            dimension = len(vector)
        latency_ms = max(1, round((time.perf_counter() - started) * 1000))
        return ModelTestResponse(ok=True, message=result_message, latency_ms=latency_ms, dimension=dimension)
    except Exception as exc:  # noqa: BLE001 - 测试接口需要返回可读业务错误
        latency_ms = max(1, round((time.perf_counter() - started) * 1000))
        if isinstance(exc, APITimeoutError):
            detail = "模型响应超时，请稍后重试。"
        elif isinstance(exc, APIConnectionError):
            detail = "无法连接模型服务，请检查地址和网络。"
        elif isinstance(exc, APIStatusError):
            hints = {
                401: "请检查 API Key 和请求头",
                403: "请检查模型访问权限和请求头",
                404: "请检查 API 地址和模型名称",
                429: "请检查调用额度或稍后重试",
                502: "请检查模型网关的路由、Host 请求头及后端服务状态",
            }
            detail = f"服务返回 HTTP {exc.status_code}，{hints.get(exc.status_code, '请检查模型服务配置')}。"
        else:
            detail = "未收到有效模型响应，请检查模型配置。"
        return ModelTestResponse(ok=False, message=f"连接失败：{detail}", latency_ms=latency_ms)


@router.put("/{model_id}", response_model=ModelCatalogResponse, summary="编辑模型")
async def update_model(
    model_id: str,
    request: ModelUpdateRequest,
    http_request: Request,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelCatalogResponse:
    """编辑模型目录中的一条记录。"""
    state = await get_model_catalog_store().load()
    model = next((item for item in state.get("models", []) if item.get("id") == model_id), None)
    if model is None:
        raise HTTPException(status_code=404, detail="模型不存在。")
    model["name"] = request.name.strip()
    model["provider"] = request.provider.strip() or "OpenAI Compatible"
    model["api_base"] = _validate_api_base(request.api_base)
    model["request_headers"] = _resolve_headers(request.request_headers, model.get("request_headers", {}))
    if request.api_key and request.api_key.strip():
        model["api_key"] = request.api_key.strip()
    if model.get("type") == "chat":
        model["context_window"] = request.context_window or 128_000
        if request.upstream_format is not None:
            model["upstream_format"] = request.upstream_format
        if request.structured_output_format is not None:
            model["structured_output_format"] = request.structured_output_format
        if request.reasoning_efforts is not None:
            model["reasoning_efforts"] = list(dict.fromkeys(request.reasoning_efforts))
    await _save_model_catalog(state)
    await _reset_runtime(http_request)
    return _catalog_response(state)


@router.delete("/{model_id}", response_model=ModelCatalogResponse, summary="删除模型")
async def delete_model(
    model_id: str,
    http_request: Request,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelCatalogResponse:
    """删除模型；当前活动模型不可直接删除。"""
    state = await get_model_catalog_store().load()
    model = next((item for item in state.get("models", []) if item.get("id") == model_id), None)
    if model is None:
        raise HTTPException(status_code=404, detail="模型不存在。")
    active_key = "active_chat_model_id" if model.get("type") == "chat" else "active_embedding_model_id"
    if state.get(active_key) == model_id:
        raise HTTPException(status_code=409, detail="请先切换其他模型，再删除当前活动模型。")
    state["models"] = [item for item in state.get("models", []) if item.get("id") != model_id]
    await _save_model_catalog(state)
    await _reset_runtime(http_request)
    return _catalog_response(state)


@router.post("/{model_id}/activate", response_model=ModelCatalogResponse, summary="启用模型")
async def activate_model(
    model_id: str,
    request: ModelActivateRequest,
    http_request: Request,
    actor: CurrentActor = Depends(require_permission("/api/models", "write")),
) -> ModelCatalogResponse:
    """切换指定类型的活动模型。"""
    state = await get_model_catalog_store().load()
    model = next((item for item in state.get("models", []) if item.get("id") == model_id), None)
    if model is None or model.get("type") != request.type:
        raise HTTPException(status_code=404, detail="指定类型的模型不存在。")
    state["active_chat_model_id" if request.type == "chat" else "active_embedding_model_id"] = model_id
    await _save_model_catalog(state)
    await _reset_runtime(http_request)
    return _catalog_response(state)
