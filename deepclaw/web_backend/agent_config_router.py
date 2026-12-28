"""全局智能体配置管理接口。"""

from fastapi import APIRouter, Depends, HTTPException

from deepclaw.web_backend.agent_config_schemas import (
    AgentConfigResponse,
    AgentConfigUpdateRequest,
)
from deepclaw.web_backend.agent_config_store import (
    AgentGlobalConfigChangedError,
    get_agent_config_store,
)
from deepclaw.web_backend.auth.rbac.dependencies import require_permission


router = APIRouter(prefix="/api/agent", tags=["agent-config"])


@router.get(
    "/config",
    response_model=AgentConfigResponse,
    dependencies=[Depends(require_permission("/api/agent/config", "manage"))],
)
async def get_agent_config() -> AgentConfigResponse:
    """读取全局智能体后端和新对话默认运行模式。

    Args:
        无。
    """
    state = await get_agent_config_store().load()
    return AgentConfigResponse.model_validate(state)


@router.put(
    "/config",
    response_model=AgentConfigResponse,
    dependencies=[Depends(require_permission("/api/agent/config", "manage"))],
)
async def update_agent_config(
    payload: AgentConfigUpdateRequest,
) -> AgentConfigResponse:
    """保存全局智能体后端和新对话默认运行模式。

    Args:
        payload: 带并发版本的后端类型与运行模式。
    """
    try:
        state = await get_agent_config_store().save(
            backend_type=payload.backend_type,
            runtime_mode=payload.runtime_mode,
            expected_revision=payload.expected_revision,
        )
    except AgentGlobalConfigChangedError as exc:
        raise HTTPException(
            409,
            "智能体配置已被其他管理员修改，请刷新后重试。",
        ) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return AgentConfigResponse.model_validate(state)