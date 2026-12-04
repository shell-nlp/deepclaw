import asyncio

import httpx
from openai import APIStatusError

from deepclaw.web_backend import model_router


def _api_status_error(status_code: int, message: str) -> APIStatusError:
    """构造 OpenAI 兼容状态错误。

    Args:
        status_code: HTTP 状态码。
        message: 上游错误说明。

    Returns:
        可供分类逻辑测试的状态错误。
    """
    request = httpx.Request("POST", "https://example.test/v1/chat/completions")
    response = httpx.Response(status_code, request=request)
    return APIStatusError(message, response=response, body={"error": {"message": message}})


def test_reasoning_effort_rejection_requires_capability_error() -> None:
    """验证只有明确的推理等级错误会被识别为能力不支持。

    Args:
        无。
    """
    capability_error = _api_status_error(
        400,
        "Unexpected reasoning effort high. Supported types are xhigh, medium, and low.",
    )
    unrelated_error = _api_status_error(400, "Invalid model name")

    assert model_router._is_reasoning_effort_rejection(capability_error)
    assert not model_router._is_reasoning_effort_rejection(unrelated_error)


def test_detect_reasoning_efforts_returns_supported_subset(monkeypatch) -> None:
    """验证自动检测会返回上游接受的推理等级。

    Args:
        monkeypatch: pytest 提供的运行时替换工具。
    """

    async def fake_probe(model: dict, effort: str):
        """模拟只支持三档的上游。

        Args:
            model: 待测模型配置。
            effort: 当前推理等级。

        Returns:
            单档探测结果。
        """
        supported = effort in {"low", "medium", "xhigh"}
        return effort, supported, "" if supported else "reasoning effort unsupported"

    monkeypatch.setattr(model_router, "_probe_reasoning_effort", fake_probe)
    result = asyncio.run(model_router._detect_reasoning_efforts({"name": "test"}))

    assert result.ok is True
    assert result.supported_efforts == ["low", "medium", "xhigh"]


def test_detect_reasoning_efforts_reports_non_capability_failure(monkeypatch) -> None:
    """验证网络类异常不会被误判为推理等级不支持。

    Args:
        monkeypatch: pytest 提供的运行时替换工具。
    """

    async def fake_probe(model: dict, effort: str):
        """模拟模型服务不可达。

        Args:
            model: 待测模型配置。
            effort: 当前推理等级。
        """
        if effort == "low":
            raise RuntimeError("network unavailable")
        return effort, True, ""

    monkeypatch.setattr(model_router, "_probe_reasoning_effort", fake_probe)
    result = asyncio.run(model_router._detect_reasoning_efforts({"name": "test"}))

    assert result.ok is False
    assert result.supported_efforts == []
