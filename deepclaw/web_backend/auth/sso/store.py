"""SSO 提供方配置的持久化。"""

import json

from loguru import logger
from sqlmodel import delete, select

from deepclaw.settings import settings
from deepclaw.utils.db import (
    build_async_sessionmaker,
    create_async_engine_from_url,
    create_metadata_tables,
    uses_managed_postgres,
)
from deepclaw.web_backend.auth.models import utc_now
from deepclaw.web_backend.auth.sso.models import SsoProviderRecord
from deepclaw.web_backend.auth.sso.schemas import SsoProviderInput, normalize_scopes
from deepclaw.web_backend.db import resolve_metadata_db_url


class SsoProviderStore:
    """读写 sso_providers 表。

    Args:
        db_url: 可选数据库地址，测试时可显式传入。
    """

    def __init__(self, db_url: str | None = None) -> None:
        self.db_url = db_url or resolve_metadata_db_url()
        self.engine = create_async_engine_from_url(self.db_url)
        self.async_session = build_async_sessionmaker(self.engine)
        self._init_done = False

    async def initialize(self) -> None:
        """建表，并在空库时导入一次环境变量种子。

        Args:
            无。
        """
        if self._init_done:
            return
        if not uses_managed_postgres(self.db_url):
            async with self.engine.begin() as connection:
                await connection.run_sync(create_metadata_tables)
        # 先标记完成，避免种子导入里的 upsert 再次触发初始化。
        self._init_done = True
        await self._seed_if_empty()

    async def _seed_if_empty(self) -> None:
        """只在表为空时导入 SSO_PROVIDERS_SEED，避免与界面配置形成双源。

        Args:
            无。
        """
        raw = settings.SSO_PROVIDERS_SEED.strip()
        if not raw:
            return
        async with self.async_session() as session:
            existing = (await session.exec(select(SsoProviderRecord).limit(1))).first()
            if existing is not None:
                return
        try:
            items = json.loads(raw)
            if not isinstance(items, list):
                raise ValueError("SSO_PROVIDERS_SEED 必须是 JSON 数组。")
            for item in items:
                payload = SsoProviderInput.model_validate(item)
                await self.upsert(payload, allow_keep_secret=False)
            logger.info("已从环境变量导入 {} 个 SSO 提供方", len(items))
        except Exception as exc:
            logger.warning("SSO_PROVIDERS_SEED 导入失败：{}", exc)

    async def list_providers(self, *, enabled_only: bool = False) -> list[SsoProviderRecord]:
        """列出提供方配置。

        Args:
            enabled_only: 只返回启用的提供方。
        """
        await self.initialize()
        async with self.async_session() as session:
            statement = select(SsoProviderRecord).order_by(SsoProviderRecord.code)
            if enabled_only:
                statement = statement.where(SsoProviderRecord.enabled.is_(True))
            return list((await session.exec(statement)).all())

    async def get_provider(self, code: str) -> SsoProviderRecord | None:
        """按编码读取提供方。

        Args:
            code: 提供方编码。
        """
        await self.initialize()
        async with self.async_session() as session:
            return await session.get(SsoProviderRecord, code)

    async def upsert(
        self,
        payload: SsoProviderInput,
        *,
        allow_keep_secret: bool = True,
    ) -> SsoProviderRecord:
        """新增或更新提供方，留空密钥时保留旧值。

        Args:
            payload: 表单内容。
            allow_keep_secret: 为真时空密钥表示不修改已有密钥。
        """
        await self.initialize()
        async with self.async_session() as session:
            record = await session.get(SsoProviderRecord, payload.code)
            now = utc_now()
            if record is None:
                if not payload.client_secret:
                    raise ValueError("新增提供方必须填写 Client Secret。")
                record = SsoProviderRecord(
                    code=payload.code,
                    display_name=payload.display_name,
                    enabled=payload.enabled,
                    issuer=payload.issuer,
                    client_id=payload.client_id,
                    client_secret=payload.client_secret,
                    scopes=normalize_scopes(payload.scopes),
                    token_auth_method=payload.token_auth_method,
                    subject_claim=payload.subject_claim,
                    email_claim=payload.email_claim,
                    name_claim=payload.name_claim,
                    username_claim=payload.username_claim,
                    role_claim=payload.role_claim,
                    role_map=payload.role_map,
                    default_role=payload.default_role,
                    created_at=now,
                    updated_at=now,
                )
                session.add(record)
            else:
                record.display_name = payload.display_name
                record.enabled = payload.enabled
                record.issuer = payload.issuer
                record.client_id = payload.client_id
                if payload.client_secret:
                    record.client_secret = payload.client_secret
                elif not allow_keep_secret:
                    raise ValueError("新增提供方必须填写 Client Secret。")
                record.scopes = normalize_scopes(payload.scopes)
                record.token_auth_method = payload.token_auth_method
                record.subject_claim = payload.subject_claim
                record.email_claim = payload.email_claim
                record.name_claim = payload.name_claim
                record.username_claim = payload.username_claim
                record.role_claim = payload.role_claim
                record.role_map = payload.role_map
                record.default_role = payload.default_role
                record.updated_at = now
                session.add(record)
            await session.commit()
            await session.refresh(record)
            return record

    async def delete_provider(self, code: str) -> bool:
        """删除提供方配置。

        Args:
            code: 提供方编码。
        """
        await self.initialize()
        async with self.async_session() as session:
            record = await session.get(SsoProviderRecord, code)
            if record is None:
                return False
            await session.delete(record)
            await session.commit()
            return True

    async def close(self) -> None:
        """释放连接池。

        Args:
            无。
        """
        await self.engine.dispose()


_store: SsoProviderStore | None = None


def get_sso_provider_store() -> SsoProviderStore:
    """返回进程内共享的提供方配置存储。

    Args:
        无。
    """
    global _store
    if _store is None:
        _store = SsoProviderStore()
    return _store


def validate_sso_settings() -> list[str]:
    """校验启用 SSO 所需的全局配置。

    Returns:
        list[str]: 配置问题列表，空列表表示通过。
    """
    if not settings.SSO_ENABLED:
        return []
    problems: list[str] = []
    if len(settings.SSO_STATE_SECRET.strip()) < 32:
        problems.append("启用 SSO 时必须配置至少 32 字符的 SSO_STATE_SECRET。")
    redirect_base = settings.SSO_REDIRECT_BASE.strip()
    if redirect_base and not redirect_base.startswith(("http://", "https://")):
        problems.append("SSO_REDIRECT_BASE 必须以 http:// 或 https:// 开头。")
    seed = settings.SSO_PROVIDERS_SEED.strip()
    if seed:
        try:
            items = json.loads(seed)
            if not isinstance(items, list):
                raise ValueError("必须是 JSON 数组")
            for item in items:
                SsoProviderInput.model_validate(item)
        except Exception as exc:
            problems.append(f"SSO_PROVIDERS_SEED 无法解析：{exc}")
    return problems
