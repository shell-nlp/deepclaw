from fastapi import APIRouter, Depends

from deepclaw.web_backend.auth.dependencies import CurrentActor, get_current_actor
from deepclaw.web_backend.auth.rbac import require_permission
from deepclaw.web_backend.channels.models import (
    ChannelBindingDeleteResult,
    ChannelBindingRead,
)
from deepclaw.web_backend.channels.store import ChannelStore, get_channel_store
from deepclaw.web_backend.channels.wecom.schemas import WeComBindingRequest
from deepclaw.web_backend.channels.wecom.service import WeComBindingService


router = APIRouter(tags=["channels"])


def get_wecom_binding_service(
    store: ChannelStore = Depends(get_channel_store),
) -> WeComBindingService:
    """创建企业微信绑定服务。

    Args:
        store: 渠道存储。
    """
    return WeComBindingService(store=store)


@router.post(
    "/wecom/bindings",
    response_model=ChannelBindingRead,
    summary="创建企业微信绑定",
    description="为当前用户创建新的企业微信智能机器人渠道绑定。",
)
async def create_wecom_binding(
    request: WeComBindingRequest,
    actor: CurrentActor = Depends(get_current_actor),
    binding_service: WeComBindingService = Depends(get_wecom_binding_service),
    _permission: CurrentActor = Depends(require_permission("/api/channels/*", "write")),
):
    """为当前用户创建企业微信绑定。"""
    binding = await binding_service.create_binding(actor=actor, request=request)
    return ChannelBindingRead.model_validate(binding)


@router.delete(
    "/wecom/bindings/{binding_id}",
    response_model=ChannelBindingDeleteResult,
    summary="按 ID 删除企业微信绑定",
    description="根据绑定 ID 删除企业微信渠道绑定。",
)
async def delete_wecom_binding_by_id(
    binding_id: int,
    actor: CurrentActor = Depends(get_current_actor),
    binding_service: WeComBindingService = Depends(get_wecom_binding_service),
    _permission: CurrentActor = Depends(require_permission("/api/channels/*", "write")),
):
    """按绑定 ID 删除企业微信绑定。"""
    deleted = await binding_service.delete_binding(actor=actor, binding_id=binding_id)
    return ChannelBindingDeleteResult(binding_id=binding_id, deleted=deleted)
