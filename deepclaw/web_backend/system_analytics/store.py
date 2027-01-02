import time
from datetime import UTC, datetime, timedelta

from loguru import logger
from sqlalchemy import case, func, or_, text
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import delete, select

from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    create_metadata_tables,
    uses_managed_database,
)
from deepclaw.utils.time_utils import shanghai_tz
from deepclaw.web_backend.auth.models import AuthUser
from deepclaw.web_backend.db import resolve_database_url
from deepclaw.web_backend.system_analytics.models import ChatUsageRecord, UserPresenceSession
from deepclaw.web_backend.system_analytics.schemas import (
    AccountUsageItemResponse,
    AccountUsagePageResponse,
    UsageOverviewResponse,
)

ONLINE_WINDOW_SECONDS = 120
PRESENCE_RETENTION_SECONDS = 3600
PRESENCE_PRUNE_INTERVAL_SECONDS = 300


def _as_utc_naive(value: datetime) -> datetime:
    """把带时区时间转换为数据库使用的 UTC 无时区时间。

    Args:
        value: 带时区时间。

    Returns:
        UTC 无时区时间。
    """
    return value.astimezone(UTC).replace(tzinfo=None)


class SystemAnalyticsStore:
    """从统一元数据数据库读取在线和问答使用统计。

    Args:
        db_url: 可选元数据数据库地址，测试或独立调用时可显式传入。
    """

    def __init__(self, db_url: str | None = None) -> None:
        self.db_url = db_url or resolve_database_url()
        self.engine = create_async_engine_from_url(self.db_url)
        self.async_session = build_async_sessionmaker(self.engine)
        self._init_done = False
        self._last_presence_prune_at = 0.0

    async def initialize(self) -> None:
        """确保统计表存在，并把历史 Run 回填为使用量记录。

        Args:
            无。
        """
        if self._init_done:
            return
        if not uses_managed_database(self.db_url):
            async with self.engine.begin() as connection:
                await connection.run_sync(create_metadata_tables)
        await self._backfill_usage_from_runs()
        self._init_done = True

    async def _backfill_usage_from_runs(self) -> None:
        """仅在统计表为空时，用已有 AG-UI Run 回填使用量。

        托管 PostgreSQL 由 Alembic 迁移负责回填；这里覆盖迁移未启用的部署，
        避免概览长期显示历史上从未使用。

        Args:
            无。
        """
        try:
            async with self.async_session() as session:
                existing = (
                    await session.exec(select(func.count()).select_from(ChatUsageRecord))
                ).one()
                if existing:
                    return
                await session.exec(text(
                    "INSERT INTO chat_usage_records (run_id, user_id, created_at) "
                    "SELECT run_id, owner_user_id, created_at FROM agui_runs "
                    # SQLite 需要 WHERE 消除 SELECT ... FROM 与 ON CONFLICT 的语法歧义
                    "WHERE 1=1 ON CONFLICT (run_id) DO NOTHING"
                ))
                await session.commit()
        except Exception as exc:
            logger.warning("使用量历史回填跳过：{}", exc)

    async def set_presence(self, *, user_id: str, session_id: str, active: bool) -> None:
        """登记或撤销一个浏览器标签页的在线心跳。

        Args:
            user_id: 当前登录用户 ID。
            session_id: 浏览器标签页会话 ID。
            active: 页面当前是否在线。
        """
        await self.initialize()
        now = datetime.now(UTC).replace(tzinfo=None)
        async with self.async_session() as session:
            if not active:
                await session.exec(
                    delete(UserPresenceSession).where(
                        UserPresenceSession.user_id == user_id,
                        UserPresenceSession.session_id == session_id,
                    )
                )
                await session.commit()
                return

            values = {
                "user_id": user_id,
                "session_id": session_id,
                "last_seen_at": now,
                "created_at": now,
            }
            if self.db_url.startswith("postgresql"):
                statement = postgresql_insert(UserPresenceSession).values(**values)
            else:
                statement = sqlite_insert(UserPresenceSession).values(**values)
            statement = statement.on_conflict_do_update(
                index_elements=["user_id", "session_id"],
                set_={"last_seen_at": now},
            )
            await session.exec(statement)
            await session.commit()

        if time.monotonic() - self._last_presence_prune_at >= PRESENCE_PRUNE_INTERVAL_SECONDS:
            await self._prune_stale_presence(now)

    async def _prune_stale_presence(self, now: datetime) -> None:
        """低频清理长期未续期的在线会话。

        Args:
            now: 当前 UTC 无时区时间。
        """
        cutoff = now - timedelta(seconds=PRESENCE_RETENTION_SECONDS)
        async with self.async_session() as session:
            await session.exec(
                delete(UserPresenceSession).where(UserPresenceSession.last_seen_at < cutoff)
            )
            await session.commit()
        self._last_presence_prune_at = time.monotonic()

    async def get_overview(self) -> UsageOverviewResponse:
        """读取当前在线用户及今日、本月问答次数。

        Args:
            无。

        Returns:
            使用概览响应。
        """
        await self.initialize()
        now = datetime.now(UTC)
        now_naive = now.replace(tzinfo=None)
        local_now = now.astimezone(shanghai_tz)
        today_start = _as_utc_naive(local_now.replace(hour=0, minute=0, second=0, microsecond=0))
        month_start = _as_utc_naive(local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))
        active_since = now_naive - timedelta(seconds=ONLINE_WINDOW_SECONDS)
        online_statement = (
            select(func.count(func.distinct(UserPresenceSession.user_id)))
            .select_from(UserPresenceSession)
            .join(AuthUser, AuthUser.user_id == UserPresenceSession.user_id)
            .where(
                UserPresenceSession.last_seen_at >= active_since,
                AuthUser.is_active.is_(True),
            )
        )
        daily_statement = select(func.count()).select_from(ChatUsageRecord).where(
            ChatUsageRecord.created_at >= today_start, ChatUsageRecord.created_at <= now_naive
        )
        monthly_statement = select(func.count()).select_from(ChatUsageRecord).where(
            ChatUsageRecord.created_at >= month_start, ChatUsageRecord.created_at <= now_naive
        )
        total_statement = select(func.count()).select_from(ChatUsageRecord)
        async with self.async_session() as session:
            online_users = (await session.exec(online_statement)).one()
            daily_usage = (await session.exec(daily_statement)).one()
            monthly_usage = (await session.exec(monthly_statement)).one()
            total_usage = (await session.exec(total_statement)).one()
        return UsageOverviewResponse(
            online_users=int(online_users),
            total_usage=int(total_usage),
            daily_usage=int(daily_usage),
            monthly_usage=int(monthly_usage),
            online_window_seconds=ONLINE_WINDOW_SECONDS,
            timezone="Asia/Shanghai",
            generated_at=now,
        )

    async def list_account_usage(
        self,
        *,
        search: str = "",
        page: int = 1,
        page_size: int = 20,
        sort_by: str = "total_usage",
    ) -> AccountUsagePageResponse:
        """按账号聚合累计、今日和本月问答次数。

        Args:
            search: 按用户名或显示名模糊搜索。
            page: 页码，从 1 开始。
            page_size: 每页账号数。
            sort_by: 排序字段，默认累计使用量。

        Returns:
            账号使用量分页响应。
        """
        await self.initialize()
        now = datetime.now(UTC)
        now_naive = now.replace(tzinfo=None)
        local_now = now.astimezone(shanghai_tz)
        today_start = _as_utc_naive(local_now.replace(hour=0, minute=0, second=0, microsecond=0))
        month_start = _as_utc_naive(local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))
        active_since = now_naive - timedelta(seconds=ONLINE_WINDOW_SECONDS)

        normalized_search = search.strip()
        filters = []
        if normalized_search:
            pattern = f"%{normalized_search}%"
            filters.append(
                or_(
                    AuthUser.username.ilike(pattern),
                    AuthUser.display_name.ilike(pattern),
                )
            )

        presence_summary = (
            select(
                UserPresenceSession.user_id.label("user_id"),
                func.max(UserPresenceSession.last_seen_at).label("last_seen_at"),
            )
            .group_by(UserPresenceSession.user_id)
            .subquery()
        )
        total_usage_expression = func.count(ChatUsageRecord.run_id)
        daily_usage_expression = func.coalesce(
            func.sum(case((ChatUsageRecord.created_at >= today_start, 1), else_=0)),
            0,
        )
        monthly_usage_expression = func.coalesce(
            func.sum(case((ChatUsageRecord.created_at >= month_start, 1), else_=0)),
            0,
        )
        last_used_expression = func.max(ChatUsageRecord.created_at)
        online_expression = case(
            (presence_summary.c.last_seen_at >= active_since, True),
            else_=False,
        )

        statement = (
            select(
                AuthUser.user_id,
                AuthUser.username,
                AuthUser.display_name,
                AuthUser.role,
                AuthUser.is_active,
                online_expression.label("online"),
                daily_usage_expression.label("daily_usage"),
                monthly_usage_expression.label("monthly_usage"),
                total_usage_expression.label("total_usage"),
                last_used_expression.label("last_used_at"),
            )
            .outerjoin(ChatUsageRecord, ChatUsageRecord.user_id == AuthUser.user_id)
            .outerjoin(presence_summary, presence_summary.c.user_id == AuthUser.user_id)
            .where(*filters)
            .group_by(
                AuthUser.user_id,
                AuthUser.username,
                AuthUser.display_name,
                AuthUser.role,
                AuthUser.is_active,
                presence_summary.c.last_seen_at,
            )
        )
        sort_expressions = {
            "daily_usage": (daily_usage_expression.desc(), total_usage_expression.desc()),
            "monthly_usage": (monthly_usage_expression.desc(), total_usage_expression.desc()),
            "total_usage": (total_usage_expression.desc(), monthly_usage_expression.desc()),
            "last_used_at": (last_used_expression.desc(), total_usage_expression.desc()),
        }
        selected_sort = sort_expressions.get(sort_by, sort_expressions["total_usage"])
        statement = statement.order_by(*selected_sort, AuthUser.username.asc()).offset(
            (page - 1) * page_size
        ).limit(page_size)
        count_statement = select(func.count()).select_from(AuthUser).where(*filters)

        async with self.async_session() as session:
            rows = (await session.exec(statement)).all()
            total = (await session.exec(count_statement)).one()

        items = []
        for row in rows:
            last_used_at = row[9]
            if last_used_at is not None and last_used_at.tzinfo is None:
                last_used_at = last_used_at.replace(tzinfo=UTC)
            items.append(
                AccountUsageItemResponse(
                    user_id=row[0],
                    username=row[1],
                    display_name=row[2],
                    role=row[3],
                    is_active=bool(row[4]),
                    online=bool(row[5]),
                    daily_usage=int(row[6] or 0),
                    monthly_usage=int(row[7] or 0),
                    total_usage=int(row[8] or 0),
                    last_used_at=last_used_at,
                )
            )
        return AccountUsagePageResponse(
            items=items,
            total=int(total),
            page=page,
            page_size=page_size,
        )

    async def close(self) -> None:
        """释放数据库连接池。

        Args:
            无。
        """
        await self.engine.dispose()


_system_analytics_store: SystemAnalyticsStore | None = None


def get_system_analytics_store() -> SystemAnalyticsStore:
    """返回进程内共享的系统统计存储。

    Args:
        无。

    Returns:
        系统统计存储实例。
    """
    global _system_analytics_store
    if _system_analytics_store is None:
        _system_analytics_store = SystemAnalyticsStore()
        logger.info("系统使用统计存储已初始化")
    return _system_analytics_store
