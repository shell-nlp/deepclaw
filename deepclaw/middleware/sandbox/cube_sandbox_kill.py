"""CubeSandbox 沙箱回收中间件。"""

import asyncio

from langchain.agents.middleware import AgentMiddleware
from loguru import logger

from deepclaw.sandbox.cube_sandbox import CubeSandbox

cube_sandbox = CubeSandbox()


class CubeSandboxKillMiddleware(AgentMiddleware):
    """在 Agent 执行完成后回收当前用户的 CubeSandbox。"""

    def after_agent(self, state, runtime):
        """杀死当前用户沙箱并清理 store 记录。

        Args:
            state: Agent 状态。
            runtime: LangGraph 运行时。
        """
        user_id = (state or {}).get("user_id", "default")
        store_key = (f"user_{user_id}",)
        store_item = runtime.store.get(store_key, "cube_sandbox_id")
        if not store_item:
            return

        sandbox_id = store_item.value["sandbox_id"]
        try:
            cube_sandbox.connect_sandbox(sandbox_id).kill()
        except Exception as exc:
            logger.warning(f"杀死 CubeSandbox {sandbox_id} 失败({exc})，清理 store 记录")
        runtime.store.delete(store_key, "cube_sandbox_id")
        logger.debug(f"用户 {user_id} 的 CubeSandbox 已回收，ID 为 {sandbox_id}")

    async def aafter_agent(self, state, runtime):
        return await asyncio.to_thread(self.after_agent, state, runtime)
