from typing import Any

from deepclaw.web_backend.auth.dependencies import CurrentActor
from deepclaw.web_backend.channels.common import (
    ensure_binding_access,
    ensure_binding_owner_or_manager_match,
    manager_user_id_from_actor,
)
from deepclaw.web_backend.channels.models import ChannelBinding
from deepclaw.web_backend.channels.store import ChannelStore, get_channel_store
from deepclaw.web_backend.channels.wecom.runtime import (
    start_wecom_runtime,
    stop_wecom_runtime,
)
from deepclaw.web_backend.channels.wecom.schemas import WeComBindingRequest


class WeComBindingService:
    """企业微信智能机器人渠道绑定编排服务。"""

    def __init__(self, *, store: ChannelStore | None = None) -> None:
        self.store = store or get_channel_store()

    def _binding_fields(self, request: WeComBindingRequest) -> dict[str, Any]:
        """从请求中提取企业微信绑定需要的凭据与配置。

        Args:
            request: 企业微信绑定创建请求。
        """
        return {
            "credentials": {
                "bot_id": request.bot_id.strip(),
                "secret": request.secret.strip(),
            },
            "config": {
                "streaming": request.streaming,
            },
        }

    async def create_binding(
        self,
        *,
        actor: CurrentActor,
        request: WeComBindingRequest,
    ) -> ChannelBinding:
        """为指定归属用户新建企业微信绑定并启动长连接 runtime。

        Args:
            actor: 当前鉴权主体。
            request: 企业微信绑定创建请求。
        """
        owner_user_id = request.owner_user_id or manager_user_id_from_actor(actor)
        ensure_binding_owner_or_manager_match(actor=actor, owner_user_id=owner_user_id)
        fields = self._binding_fields(request)
        binding = await self.store.create_binding(
            channel="wecom",
            owner_user_id=owner_user_id,
            manager_user_id=manager_user_id_from_actor(actor),
            display_name=request.display_name or f"WeCom {owner_user_id}",
            credentials=fields["credentials"],
            config=fields["config"],
            runtime_state={"status": "starting"},
        )
        await start_wecom_runtime(binding_id=binding.id, store=self.store)
        return binding

    async def delete_binding(
        self,
        *,
        actor: CurrentActor,
        binding_id: int,
    ) -> bool:
        """停止 runtime 并按绑定 ID 删除企业微信绑定。

        Args:
            actor: 当前鉴权主体。
            binding_id: 渠道绑定 ID。
        """
        binding = await self.store.get_binding(binding_id)
        ensure_binding_access(
            actor=actor,
            binding=binding,
            not_found_detail="WeCom binding not found",
        )
        await stop_wecom_runtime(binding_id)
        return await self.store.delete_binding(binding_id)
