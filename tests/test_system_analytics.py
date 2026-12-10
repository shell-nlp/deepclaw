import asyncio
from datetime import UTC, datetime, timedelta

from sqlmodel import select

from deepclaw.web_backend.agent.run_store import RunState, SqlRunStore
from deepclaw.web_backend.auth.models import AuthUser
from deepclaw.web_backend.common.agui_schemas import AgUiRunRequest
from deepclaw.web_backend.system_analytics.models import ChatUsageRecord, UserPresenceSession
from deepclaw.web_backend.system_analytics.store import SystemAnalyticsStore


def _payload(run_id: str = "run-usage-1") -> dict:
    """构造最小 AG-UI 请求。

    Args:
        run_id: Run ID。
    """
    return {
        "agentId": "agent",
        "threadId": "thread-usage-1",
        "runId": run_id,
        "state": {},
        "messages": [{"id": "message-1", "role": "user", "content": "你好"}],
        "tools": [],
        "context": [],
        "forwardedProps": {},
    }


def test_sql_run_store_records_usage_once(tmp_path):
    """验证新 Run 在同一事务内记录问答使用量且保留幂等性。"""
    db_url = f"sqlite:///{(tmp_path / 'usage.db').as_posix()}"

    async def _test() -> None:
        run_store = SqlRunStore(db_url)
        request = AgUiRunRequest.model_validate(_payload())
        state = RunState(
            run_id=request.run_id,
            thread_id=request.thread_id,
            input=request,
            owner_user_id="user-1",
            agent_id=request.agent_id or "agent",
        )

        assert await run_store.create_run(state) is True
        assert await run_store.create_run(state) is False
        async with run_store.async_session() as session:
            records = (await session.exec(select(ChatUsageRecord))).all()
        assert [(record.run_id, record.user_id) for record in records] == [
            ("run-usage-1", "user-1")
        ]
        await run_store.close()

    asyncio.run(_test())


def test_usage_overview_counts_distinct_active_users_and_chat_usage(tmp_path):
    """验证在线人数去重以及今日、本月使用量统计。"""
    db_url = f"sqlite:///{(tmp_path / 'overview.db').as_posix()}"
    store = SystemAnalyticsStore(db_url)

    async def _test() -> None:
        await store.initialize()
        now = datetime.now(UTC).replace(tzinfo=None)
        async with store.async_session() as session:
            session.add_all(
                [
                    AuthUser(user_id="active-1", username="active-1", password_hash="x", is_active=True),
                    AuthUser(user_id="active-2", username="active-2", password_hash="x", is_active=True),
                    AuthUser(user_id="active-3", username="active-3", password_hash="x", is_active=True),
                    AuthUser(user_id="disabled", username="disabled", password_hash="x", is_active=False),
                ]
            )
            session.add_all(
                [
                    UserPresenceSession(
                        user_id="active-1",
                        session_id="session-1",
                        last_seen_at=now - timedelta(seconds=30),
                    ),
                    UserPresenceSession(
                        user_id="active-1",
                        session_id="session-2",
                        last_seen_at=now - timedelta(seconds=60),
                    ),
                    UserPresenceSession(
                        user_id="active-2",
                        session_id="session-3",
                        last_seen_at=now - timedelta(seconds=90),
                    ),
                    UserPresenceSession(
                        user_id="active-3",
                        session_id="session-stale",
                        last_seen_at=now - timedelta(seconds=121),
                    ),
                    UserPresenceSession(
                        user_id="disabled",
                        session_id="session-4",
                        last_seen_at=now,
                    ),
                ]
            )
            session.add_all(
                [
                    ChatUsageRecord(run_id="today-1", user_id="active-1", created_at=now - timedelta(minutes=5)),
                    ChatUsageRecord(run_id="today-2", user_id="active-2", created_at=now - timedelta(hours=1)),
                    ChatUsageRecord(run_id="month-1", user_id="active-1", created_at=now - timedelta(days=1)),
                    ChatUsageRecord(run_id="old-1", user_id="active-1", created_at=now - timedelta(days=40)),
                ]
            )
            await session.commit()

        overview = await store.get_overview()

        assert overview.online_users == 2
        assert overview.total_usage == 4
        assert overview.daily_usage == 2
        assert overview.monthly_usage == 3
        assert overview.online_window_seconds == 120
        assert overview.timezone == "Asia/Shanghai"

    try:
        asyncio.run(_test())
    finally:
        asyncio.run(store.close())


def test_account_usage_lists_all_accounts_and_sorts_by_total_descending(tmp_path):
    """验证账号使用量包含零使用账号并按累计次数降序排列。"""
    db_url = f"sqlite:///{(tmp_path / 'account-usage.db').as_posix()}"
    store = SystemAnalyticsStore(db_url)

    async def _test() -> None:
        await store.initialize()
        now = datetime.now(UTC).replace(tzinfo=None)
        async with store.async_session() as session:
            session.add_all(
                [
                    AuthUser(user_id="alice", username="alice", display_name="爱丽丝", password_hash="x", is_active=True),
                    AuthUser(user_id="bob", username="bob", password_hash="x", is_active=True),
                    AuthUser(user_id="carol", username="carol", password_hash="x", is_active=True),
                    UserPresenceSession(
                        user_id="alice",
                        session_id="alice-session",
                        last_seen_at=now - timedelta(seconds=10),
                    ),
                    ChatUsageRecord(run_id="a1", user_id="alice", created_at=now - timedelta(minutes=1)),
                    ChatUsageRecord(run_id="a2", user_id="alice", created_at=now - timedelta(minutes=2)),
                    ChatUsageRecord(run_id="a3", user_id="alice", created_at=now - timedelta(days=40)),
                    ChatUsageRecord(run_id="b1", user_id="bob", created_at=now - timedelta(minutes=5)),
                ]
            )
            await session.commit()

        page = await store.list_account_usage()
        assert [item.username for item in page.items] == ["alice", "bob", "carol"]
        assert [item.total_usage for item in page.items] == [3, 1, 0]
        assert page.items[0].online is True
        assert page.items[0].daily_usage == 2

        search_page = await store.list_account_usage(search="爱丽")
        assert [item.username for item in search_page.items] == ["alice"]

        second_page = await store.list_account_usage(page=2, page_size=2)
        assert second_page.page == 2
        assert second_page.page_size == 2
        assert [item.username for item in second_page.items] == ["carol"]

    try:
        asyncio.run(_test())
    finally:
        asyncio.run(store.close())


def test_presence_heartbeat_can_go_online_and_offline(tmp_path):
    """验证浏览器心跳可立即上线并主动下线。"""
    db_url = f"sqlite:///{(tmp_path / 'presence.db').as_posix()}"
    store = SystemAnalyticsStore(db_url)

    async def _test() -> None:
        await store.initialize()
        async with store.async_session() as session:
            session.add(AuthUser(user_id="user-1", username="user-1", password_hash="x", is_active=True))
            await session.commit()

        await store.set_presence(user_id="user-1", session_id="session-1", active=True)
        assert (await store.get_overview()).online_users == 1

        await store.set_presence(user_id="user-1", session_id="session-1", active=False)
        assert (await store.get_overview()).online_users == 0

    try:
        asyncio.run(_test())
    finally:
        asyncio.run(store.close())
