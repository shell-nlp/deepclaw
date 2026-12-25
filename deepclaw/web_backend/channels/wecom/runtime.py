import asyncio
from contextlib import suppress
from collections.abc import Callable
from typing import Any

from loguru import logger

from deepclaw.web_backend.channels.models import ChannelBinding, ChannelMessage
from deepclaw.web_backend.channels.runtime_manager import get_channel_runtime_manager
from deepclaw.web_backend.channels.service import ChannelService
from deepclaw.web_backend.channels.store import ChannelStore, get_channel_store
from deepclaw.web_backend.channels.wecom.adapter import WeComAdapter
from deepclaw.web_backend.channels.wecom.client import (
    EVENT_CALLBACK_CMD,
    MESSAGE_CALLBACK_CMD,
    WeComClient,
)


ClientFactory = Callable[[ChannelBinding], WeComClient]


class WeComRuntime:
    """单个企业微信绑定对应一个长连接 runtime。"""

    def __init__(
        self,
        *,
        binding: ChannelBinding,
        service: ChannelService | None = None,
        store: ChannelStore | None = None,
        client_factory: ClientFactory | None = None,
    ):
        self.binding = binding
        self.service = service or ChannelService(store=store)
        self.store = store
        self.client_factory = client_factory
        self.client: WeComClient | None = None
        self.adapter = WeComAdapter(binding=binding)
        self._stop_event = asyncio.Event()
        self._message_tasks: set[asyncio.Task[Any]] = set()

    async def handle_frame(self, frame: dict[str, Any]) -> None:
        """同步处理一条消息回调帧，便于直接调用与测试。

        Args:
            frame: 企业微信 WebSocket 回调帧。
        """
        message = await self._parse_message(frame)
        if message is None:
            return
        await self.service.process_message(message, self.adapter)

    async def run_forever(self) -> None:
        """建立长连接并同步绑定运行状态，退出时回收连接与消息任务。"""
        await self._connection_status("starting")
        client: WeComClient | None = None
        connection_task: asyncio.Task[Any] | None = None
        stop_task: asyncio.Task[Any] | None = None
        failed = False
        try:
            if self.store is not None and self.binding.id is not None:
                latest = await self.store.get_binding(self.binding.id)
                if latest is None:
                    return
                self.binding = latest
                self.adapter.binding = latest
            client = self._build_client()
            self.client = client
            self.adapter.client = client
            if self.binding.id is not None:
                _active_wecom_clients[self.binding.id] = client
            await client.connect()
            await self._connection_status("connected")
            connection_task = asyncio.create_task(self._consume_frames(client))
            stop_task = asyncio.create_task(self._stop_event.wait())
            done, _ = await asyncio.wait(
                [connection_task, stop_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            if connection_task in done:
                await connection_task
                raise ConnectionError("企业微信连接已退出")
        except asyncio.CancelledError:
            raise
        except Exception:
            failed = True
            await self._connection_status("error")
            raise
        finally:
            self.client = None
            tasks = [
                task
                for task in [connection_task, stop_task, *self._message_tasks]
                if task is not None
            ]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self._message_tasks.clear()
            if client is not None:
                await client.close()
                if self.binding.id is not None and _active_wecom_clients.get(self.binding.id) is client:
                    _active_wecom_clients.pop(self.binding.id, None)
            if not failed:
                await self._connection_status("stopped")

    async def stop(self) -> None:
        """请求结束运行，连接与消息任务由运行协程统一回收。"""
        self._stop_event.set()

    async def _consume_frames(self, client: WeComClient) -> None:
        """持续消费服务端推送帧，连接关闭时返回。

        Args:
            client: 当前长连接客户端。
        """
        async for frame in client.messages():
            if frame.get("cmd") != MESSAGE_CALLBACK_CMD:
                self._log_non_message_frame(frame)
                continue
            try:
                await self._accept_frame(frame)
            except Exception:
                logger.exception("企业微信消息接收失败: binding_id={}", self.binding.id)

    async def _accept_frame(self, frame: dict[str, Any]) -> None:
        """先持久化消息，再异步处理，避免 Agent 阻塞后续帧接收。

        Args:
            frame: 企业微信消息回调帧。
        """
        message = await self._parse_message(frame)
        if message is None:
            return
        await self.service.accept_message(message)
        task = asyncio.create_task(self.service.process_message(message, self.adapter))
        self._message_tasks.add(task)
        task.add_done_callback(self._message_tasks.discard)
        task.add_done_callback(self._log_event_processing_error)

    async def _parse_message(self, frame: dict[str, Any]) -> ChannelMessage | None:
        """解析消息帧并补齐绑定归属信息。

        Args:
            frame: 企业微信回调帧。
        """
        if frame.get("cmd") != MESSAGE_CALLBACK_CMD:
            return None
        message = await self.adapter.parse_event(frame)
        if not message.text.strip():
            logger.info(
                "企业微信收到无文本消息，已跳过: binding_id={} type={}",
                self.binding.id,
                message.message_type,
            )
            return None
        message.user_id = self.binding.owner_user_id
        message.manager_user_id = self.binding.manager_user_id
        message.binding_id = self.binding.id
        return message

    def _build_client(self) -> WeComClient:
        """按当前绑定凭据构造长连接客户端。"""
        if self.client_factory is not None:
            return self.client_factory(self.binding)
        credentials = dict(self.binding.credentials or {})
        return WeComClient(
            bot_id=str(credentials.get("bot_id") or ""),
            secret=str(credentials.get("secret") or ""),
        )

    def _log_non_message_frame(self, frame: dict[str, Any]) -> None:
        """记录非消息类回调帧，例如进入会话或被踢下线事件。

        Args:
            frame: 企业微信回调帧。
        """
        if frame.get("cmd") != EVENT_CALLBACK_CMD:
            return
        body = frame.get("body") if isinstance(frame.get("body"), dict) else {}
        event = body.get("event") if isinstance(body.get("event"), dict) else {}
        event_type = str(event.get("eventtype") or "")
        if event_type == "disconnected_event":
            logger.warning("企业微信通知当前连接已被新连接替换: binding_id={}", self.binding.id)
            return
        logger.info("忽略企业微信事件回调: binding_id={} event={}", self.binding.id, event_type)

    def _log_event_processing_error(self, future: asyncio.Future[Any]) -> None:
        """记录企业微信入站消息处理异常。

        Args:
            future: 入站消息协程对应的 Future。
        """
        if future.cancelled():
            return
        try:
            future.result()
        except Exception:
            logger.exception("企业微信消息处理失败: binding_id={}", self.binding.id)

    async def _connection_status(self, status: str) -> None:
        """保存当前连接状态。

        Args:
            status: 连接状态。
        """
        await self._sync_binding_state(runtime_state={"status": status})

    async def _sync_binding_state(
        self,
        *,
        runtime_state: dict[str, Any] | None = None,
        credentials: dict[str, Any] | None = None,
    ) -> None:
        if self.store is None:
            return
        if self.binding.id is not None:
            if await self.store.get_binding(self.binding.id) is None:
                return
            binding = await self.store.update_binding(
                self.binding.id,
                credentials=credentials,
                runtime_state=runtime_state,
            )
        else:
            binding = await self.store.upsert_binding(
                channel=self.binding.channel,
                owner_user_id=self.binding.owner_user_id,
                manager_user_id=self.binding.manager_user_id,
                display_name=self.binding.display_name,
                credentials=credentials,
                config=self.binding.config,
                runtime_state=runtime_state,
                status="active",
            )
        self.binding = binding
        self.adapter.binding = binding


_wecom_runtimes: dict[int, WeComRuntime] = {}
_active_wecom_clients: dict[int, WeComClient] = {}


def get_active_wecom_client(binding_id: int | None) -> WeComClient | None:
    """返回指定绑定的活跃长连接客户端，供任务恢复复用。

    Args:
        binding_id: 渠道绑定 ID。
    """
    if binding_id is None:
        return None
    return _active_wecom_clients.get(binding_id)


async def start_wecom_runtime(
    *,
    binding_id: int,
    store: ChannelStore,
) -> asyncio.Task[Any]:
    binding = await store.get_binding(binding_id)
    if binding is None:
        raise ValueError("Channel binding not found")

    runtime = _wecom_runtimes.get(binding_id)
    if runtime is None:
        runtime = WeComRuntime(binding=binding, service=ChannelService(store=store), store=store)
        _wecom_runtimes[binding_id] = runtime

    manager = get_channel_runtime_manager()
    return await manager.start(f"wecom:{binding_id}", factory=runtime.run_forever, store=store)


async def stop_wecom_runtime(binding_id: int) -> None:
    runtime = _wecom_runtimes.pop(binding_id, None)
    if runtime is not None:
        await runtime.stop()
    manager = get_channel_runtime_manager()
    await manager.stop(f"wecom:{binding_id}")


async def start_saved_wecom_runtimes(*, store: ChannelStore | None = None) -> None:
    channel_store = store or get_channel_store()
    for binding in await channel_store.list_bindings(channel="wecom"):
        credentials = binding.credentials or {}
        if not credentials.get("bot_id") or not credentials.get("secret"):
            continue
        await start_wecom_runtime(binding_id=binding.id, store=channel_store)


async def stop_wecom_runtimes() -> None:
    binding_ids = list(_wecom_runtimes.keys())
    for binding_id in binding_ids:
        with suppress(Exception):
            await stop_wecom_runtime(binding_id)
