"""企业微信智能机器人长连接客户端。

协议参考官方 `@wecom/aibot-node-sdk`：连接 `wss://openws.work.weixin.qq.com` 后
发送 `aibot_subscribe` 认证帧，定时发送 `ping` 心跳，收到 `aibot_msg_callback`
消息帧后通过 `aibot_respond_msg` 沿用回调 `req_id` 进行流式回复。
"""

import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from loguru import logger

from deepclaw.web_backend.channels.wecom.settings import wecom_settings


SUBSCRIBE_CMD = "aibot_subscribe"
HEARTBEAT_CMD = "ping"
RESPOND_CMD = "aibot_respond_msg"
SEND_MSG_CMD = "aibot_send_msg"
MESSAGE_CALLBACK_CMD = "aibot_msg_callback"
EVENT_CALLBACK_CMD = "aibot_event_callback"
STREAM_CONTENT_BYTE_LIMIT = 20000
MAX_MISSED_PONGS = 2

WsConnector = Callable[[str], Awaitable[Any]]


class WeComClientError(RuntimeError):
    """企业微信长连接或消息回复异常。"""


class WeComAuthError(WeComClientError):
    """企业微信认证失败。"""


class WeComConnectionClosedError(WeComClientError):
    """企业微信连接已断开。"""


def generate_req_id(prefix: str) -> str:
    """生成与官方 SDK 同格式的请求标识。

    Args:
        prefix: 命令前缀。
    """
    return f"{prefix}_{int(time.time() * 1000)}_{secrets.token_hex(4)}"


def build_subscribe_frame(*, bot_id: str, secret: str, req_id: str | None = None) -> dict[str, Any]:
    """构造认证订阅帧。

    Args:
        bot_id: 机器人 ID。
        secret: 机器人 Secret。
        req_id: 可选请求标识。
    """
    return {
        "cmd": SUBSCRIBE_CMD,
        "headers": {"req_id": req_id or generate_req_id(SUBSCRIBE_CMD)},
        "body": {"bot_id": bot_id, "secret": secret},
    }


def build_heartbeat_frame(req_id: str | None = None) -> dict[str, Any]:
    """构造心跳帧。

    Args:
        req_id: 可选请求标识。
    """
    return {
        "cmd": HEARTBEAT_CMD,
        "headers": {"req_id": req_id or generate_req_id(HEARTBEAT_CMD)},
    }


def build_stream_reply_frame(
    *,
    req_id: str,
    stream_id: str,
    content: str,
    finish: bool = False,
) -> dict[str, Any]:
    """构造流式回复帧。

    Args:
        req_id: 入站回调帧的 req_id。
        stream_id: 流式消息 ID。
        content: Markdown 回复内容。
        finish: 是否结束当前流式消息。
    """
    return {
        "cmd": RESPOND_CMD,
        "headers": {"req_id": req_id},
        "body": {
            "msgtype": "stream",
            "stream": {
                "id": stream_id,
                "finish": finish,
                "content": content,
            },
        },
    }


def parse_incoming_frame(message: str | bytes) -> dict[str, Any] | None:
    """解析 WebSocket 文本帧。

    Args:
        message: 原始帧文本或字节。
    """
    if isinstance(message, bytes):
        message = message.decode("utf-8", errors="ignore")
    try:
        frame = json.loads(message)
    except (TypeError, json.JSONDecodeError):
        logger.warning("企业微信返回了无法解析的帧：{!r}", str(message)[:120])
        return None
    if not isinstance(frame, dict):
        return None
    return frame


class WeComClient:
    """负责连接、认证、心跳与收发帧的企业微信智能机器人客户端。"""

    def __init__(
        self,
        *,
        bot_id: str,
        secret: str,
        ws_url: str | None = None,
        heartbeat_interval_seconds: float | None = None,
        ack_timeout_seconds: float | None = None,
        connect_timeout_seconds: float | None = None,
        connector: WsConnector | None = None,
    ):
        self.bot_id = bot_id
        self.secret = secret
        self.ws_url = ws_url or wecom_settings.WECOM_WS_URL
        self.heartbeat_interval_seconds = (
            heartbeat_interval_seconds
            if heartbeat_interval_seconds is not None
            else wecom_settings.WECOM_HEARTBEAT_INTERVAL_SECONDS
        )
        self.ack_timeout_seconds = (
            ack_timeout_seconds
            if ack_timeout_seconds is not None
            else wecom_settings.WECOM_REPLY_ACK_TIMEOUT_SECONDS
        )
        self.connect_timeout_seconds = (
            connect_timeout_seconds
            if connect_timeout_seconds is not None
            else wecom_settings.WECOM_CONNECT_TIMEOUT_SECONDS
        )
        self._connector = connector
        self._ws: Any = None
        self._reader_task: asyncio.Task[Any] | None = None
        self._heartbeat_task: asyncio.Task[Any] | None = None
        self._authenticated = asyncio.Event()
        self._auth_ready = asyncio.Event()
        self._closed = asyncio.Event()
        self._incoming: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._pending_acks: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._reply_locks: dict[str, asyncio.Lock] = {}
        self._connect_lock = asyncio.Lock()
        self._auth_error: Exception | None = None
        self._missed_pongs = 0
        self._sentinel_enqueued = False

    @property
    def is_connected(self) -> bool:
        """当前是否已完成认证并保持连接。"""
        return self._authenticated.is_set() and not self._closed.is_set()

    async def connect(self) -> None:
        """建立连接并完成认证，重复调用时复用已有连接。"""
        async with self._connect_lock:
            if self.is_connected:
                return
            self._reset_state()
            connector = self._connector or self._default_connector
            try:
                self._ws = await connector(self.ws_url)
            except Exception as exc:
                raise WeComConnectionClosedError(f"企业微信 WebSocket 连接失败：{exc}") from exc
            self._reader_task = asyncio.create_task(self._read_loop())
            try:
                await self._send_frame(
                    build_subscribe_frame(bot_id=self.bot_id, secret=self.secret)
                )
            except Exception:
                await self.close()
                raise
            try:
                await asyncio.wait_for(
                    self._auth_ready.wait(),
                    timeout=self.connect_timeout_seconds,
                )
            except TimeoutError as exc:
                await self.close()
                raise WeComConnectionClosedError("企业微信认证超时") from exc
            if self._auth_error is not None:
                error = self._auth_error
                await self.close()
                raise error
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def close(self) -> None:
        """关闭连接并回收后台任务，不抛出关闭异常。"""
        self._finish_closed()
        tasks = [
            task
            for task in [self._reader_task, self._heartbeat_task]
            if task is not None and not task.done()
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._reader_task = None
        self._heartbeat_task = None
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass

    async def messages(self) -> AsyncIterator[dict[str, Any]]:
        """按顺序产出服务端推送的消息与事件回调帧，连接关闭时结束。"""
        while True:
            frame = await self._incoming.get()
            if frame is None:
                return
            yield frame

    async def reply_stream(
        self,
        *,
        req_id: str,
        stream_id: str,
        content: str,
        finish: bool = False,
    ) -> None:
        """沿用回调 req_id 发送或更新一条流式回复并等待服务端回执。

        Args:
            req_id: 入站回调帧的请求标识。
            stream_id: 流式消息 ID。
            content: Markdown 回复内容。
            finish: 是否结束流式消息。
        """
        if not req_id:
            raise ValueError("企业微信消息缺少 req_id，无法回复")
        await self.connect()
        lock = self._reply_locks.setdefault(req_id, asyncio.Lock())
        try:
            async with lock:
                loop = asyncio.get_running_loop()
                future: asyncio.Future[dict[str, Any]] = loop.create_future()
                self._pending_acks[req_id] = future
                try:
                    await self._send_frame(
                        build_stream_reply_frame(
                            req_id=req_id,
                            stream_id=stream_id,
                            content=content,
                            finish=finish,
                        )
                    )
                    await asyncio.wait_for(future, timeout=self.ack_timeout_seconds)
                except TimeoutError as exc:
                    raise WeComClientError(f"企业微信回复回执超时：req_id={req_id}") from exc
                finally:
                    self._pending_acks.pop(req_id, None)
        finally:
            if not lock.locked():
                self._reply_locks.pop(req_id, None)

    async def _default_connector(self, url: str) -> Any:
        """使用 websockets 建立真实连接。

        Args:
            url: WebSocket 地址。
        """
        from websockets.asyncio.client import connect

        return await connect(
            url,
            ping_interval=None,
            max_size=None,
            open_timeout=self.connect_timeout_seconds,
        )

    def _reset_state(self) -> None:
        """为重连准备全新的连接状态。"""
        if self._reader_task is not None and not self._reader_task.done():
            self._reader_task.cancel()
        if self._heartbeat_task is not None and not self._heartbeat_task.done():
            self._heartbeat_task.cancel()
        self._reader_task = None
        self._heartbeat_task = None
        self._authenticated = asyncio.Event()
        self._auth_ready = asyncio.Event()
        self._closed = asyncio.Event()
        self._incoming = asyncio.Queue()
        self._pending_acks = {}
        self._auth_error = None
        self._missed_pongs = 0
        self._sentinel_enqueued = False

    async def _read_loop(self) -> None:
        """持续读取服务端帧并分发认证、心跳、回执与消息。"""
        try:
            while True:
                message = await self._ws.recv()
                frame = parse_incoming_frame(message)
                if frame is not None:
                    self._dispatch_frame(frame)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.info("企业微信连接读取结束：{}", exc)
        finally:
            self._finish_closed()

    def _dispatch_frame(self, frame: dict[str, Any]) -> None:
        """分发单个服务端帧。

        Args:
            frame: 已解析的 JSON 帧。
        """
        headers = frame.get("headers") if isinstance(frame.get("headers"), dict) else {}
        req_id = str(headers.get("req_id") or "")
        cmd = frame.get("cmd")
        if cmd in {MESSAGE_CALLBACK_CMD, EVENT_CALLBACK_CMD}:
            self._incoming.put_nowait(frame)
            return
        if req_id.startswith(SUBSCRIBE_CMD):
            errcode = frame.get("errcode")
            if errcode not in (None, 0):
                self._auth_error = WeComAuthError(
                    f"企业微信认证失败：errcode={errcode} errmsg={frame.get('errmsg') or ''}"
                )
            else:
                self._authenticated.set()
            self._auth_ready.set()
            return
        if req_id.startswith(HEARTBEAT_CMD):
            if frame.get("errcode", 0) == 0:
                self._missed_pongs = 0
            return
        pending = self._pending_acks.get(req_id)
        if pending is not None and not pending.done():
            errcode = frame.get("errcode")
            if errcode not in (None, 0):
                pending.set_exception(
                    WeComClientError(
                        f"企业微信回复失败：errcode={errcode} errmsg={frame.get('errmsg') or ''}"
                    )
                )
            else:
                pending.set_result(frame)
            return
        logger.debug("忽略未知企业微信帧：cmd={} req_id={}", cmd, req_id)

    async def _send_frame(self, frame: dict[str, Any]) -> None:
        """发送 JSON 帧。

        Args:
            frame: 完整协议帧。
        """
        ws = self._ws
        if ws is None:
            raise WeComConnectionClosedError("企业微信 WebSocket 尚未连接")
        try:
            await ws.send(json.dumps(frame, ensure_ascii=False))
        except Exception as exc:
            raise WeComConnectionClosedError(f"企业微信帧发送失败：{exc}") from exc

    async def _heartbeat_loop(self) -> None:
        """定时发送心跳，连续无响应时主动断开以触发重连。"""
        try:
            while True:
                await asyncio.sleep(self.heartbeat_interval_seconds)
                if self._missed_pongs >= MAX_MISSED_PONGS:
                    logger.warning("企业微信心跳连续无响应，关闭连接等待重连")
                    await self._terminate_socket()
                    return
                self._missed_pongs += 1
                try:
                    await self._send_frame(build_heartbeat_frame())
                except Exception:
                    return
        except asyncio.CancelledError:
            raise

    async def _terminate_socket(self) -> None:
        """触发底层连接读取失败，使心跳超时走统一断开流程。"""
        ws = self._ws
        if ws is None:
            return
        close = getattr(ws, "close", None)
        if callable(close):
            try:
                result = close()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                pass

    def _finish_closed(self) -> None:
        """标记连接已关闭，唤醒认证等待、回执等待与消息消费方。"""
        if self._closed.is_set():
            return
        self._closed.set()
        if not self._authenticated.is_set() and self._auth_error is None:
            self._auth_error = WeComConnectionClosedError("企业微信连接在认证完成前关闭")
        self._auth_ready.set()
        for future in list(self._pending_acks.values()):
            if not future.done():
                future.set_exception(WeComConnectionClosedError("企业微信连接已关闭"))
        if not self._sentinel_enqueued:
            self._sentinel_enqueued = True
            self._incoming.put_nowait(None)
