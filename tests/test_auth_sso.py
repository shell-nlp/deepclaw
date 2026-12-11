"""SSO 配置存储、身份映射与启动校验测试。"""

import asyncio
from pathlib import Path

import pytest

from deepclaw.web_backend.auth.service import AuthService
from deepclaw.web_backend.auth.sso.models import SsoProviderRecord
from deepclaw.web_backend.auth.sso.schemas import SsoProviderInput
from deepclaw.web_backend.auth.sso.service import SsoService
from deepclaw.web_backend.auth.sso.store import SsoProviderStore, validate_sso_settings
from deepclaw.web_backend.auth.store import AuthStore
from deepclaw.web_backend.common.errors import BusinessRuleError


def _db_url(tmp_path: Path, name: str) -> str:
    """构造测试用 SQLite 地址。

    Args:
        tmp_path: 临时目录。
        name: 数据库文件名。
    """
    return f"sqlite:///{(tmp_path / name).as_posix()}"


def _provider_input(code: str = "feishu", secret: str = "secret-1234") -> SsoProviderInput:
    """构造一个最小可用的提供方表单。

    Args:
        code: 提供方编码。
        secret: 客户端密钥。
    """
    return SsoProviderInput(
        code=code,
        display_name="飞书登录",
        issuer="https://open.feishu.cn",
        client_id="cli_test",
        client_secret=secret,
        scopes=["openid", "profile"],
        role_claim="groups",
        role_map={"deepclaw-admin": "admin"},
        default_role="user",
    )


def test_provider_crud_keeps_existing_secret(tmp_path):
    """验证提供方增删改查，以及留空密钥时保留旧值。"""
    url = _db_url(tmp_path, "sso.db")

    async def _run() -> None:
        store = SsoProviderStore(url)
        created = await store.upsert(_provider_input())
        assert created.code == "feishu"
        assert created.scopes == "openid profile"

        updated = await store.upsert(_provider_input(secret=""))
        assert updated.client_secret == "secret-1234"
        assert [item.code for item in await store.list_providers()] == ["feishu"]

        assert await store.delete_provider("feishu") is True
        assert await store.list_providers() == []
        await store.close()

    asyncio.run(_run())


def test_identity_login_creates_and_reuses_user(tmp_path, monkeypatch):
    """验证首次 SSO 登录建号，后续登录复用同一账号。"""
    url = _db_url(tmp_path, "auth.db")

    async def _fake_validate(self, role: str) -> str:
        """跳过真实角色目录查询。

        Args:
            role: 待校验角色。
        """
        return role

    monkeypatch.setattr(AuthService, "_validate_role", _fake_validate)

    async def _run() -> None:
        store = AuthStore(db_url=url)
        service = AuthService(
            store=store,
            admin_username=None,
            admin_password=None,
            token_expire_days=1,
        )
        first = await service.login_with_identity(
            provider="feishu",
            external_id="ou_1",
            email="zhang@example.com",
            display_name="张三",
            username_hint="ZhangSan",
            role="admin",
            auto_create=True,
        )
        second = await service.login_with_identity(
            provider="feishu",
            external_id="ou_1",
            email="zhang@example.com",
            display_name="张三",
            username_hint="ZhangSan",
            role="admin",
            auto_create=True,
        )

        assert first.user.user_id == second.user.user_id
        assert first.user.username == "zhangsan"
        assert first.user.role == "admin"
        assert first.token != second.token

        identities = await store.list_identities_by_user(first.user.user_id)
        assert [(item.provider, item.external_id) for item in identities] == [("feishu", "ou_1")]

    asyncio.run(_run())


def test_identity_login_rejects_disabled_and_unprovisioned(tmp_path):
    """验证禁用账号与关闭自动建号时的拒绝路径。"""
    url = _db_url(tmp_path, "auth2.db")

    async def _run() -> None:
        store = AuthStore(db_url=url)
        service = AuthService(
            store=store,
            admin_username=None,
            admin_password=None,
            token_expire_days=1,
        )
        issued = await service.login_with_identity(
            provider="feishu",
            external_id="ou_2",
            email=None,
            display_name=None,
            username_hint=None,
            role=None,
            auto_create=True,
        )
        await store.update_user_status(user_id=issued.user.user_id, is_active=False)
        with pytest.raises(BusinessRuleError, match="禁用"):
            await service.login_with_identity(
                provider="feishu",
                external_id="ou_2",
                email=None,
                display_name=None,
                username_hint=None,
                role=None,
                auto_create=True,
            )

        with pytest.raises(BusinessRuleError, match="尚未开通"):
            await service.login_with_identity(
                provider="feishu",
                external_id="ou_new",
                email=None,
                display_name=None,
                username_hint=None,
                role=None,
                auto_create=False,
            )

    asyncio.run(_run())


def test_role_claim_mapping():
    """验证角色 claim 支持列表并按映射表转换。"""
    provider = SsoProviderRecord(
        code="feishu",
        display_name="飞书",
        enabled=True,
        issuer="https://open.feishu.cn",
        client_id="cli",
        client_secret="secret",
        role_claim="groups",
        role_map={"deepclaw-admin": "admin"},
        default_role="",
    )
    service = SsoService(store=object())  # type: ignore[arg-type]
    assert service._resolve_role(provider, {"groups": ["other", "deepclaw-admin"]}) == "admin"
    assert service._resolve_role(provider, {"groups": ["other"]}) == "user"
    assert service._resolve_role(provider, {}) == "user"


def test_validate_sso_settings(monkeypatch):
    """验证启用 SSO 时强制要求 state 密钥与合法种子。"""
    from deepclaw.settings import settings

    monkeypatch.setattr(settings, "SSO_ENABLED", True)
    monkeypatch.setattr(settings, "SSO_STATE_SECRET", "too-short")
    monkeypatch.setattr(settings, "SSO_PROVIDERS_SEED", "{bad json")
    problems = validate_sso_settings()
    assert any("SSO_STATE_SECRET" in item for item in problems)
    assert any("SSO_PROVIDERS_SEED" in item for item in problems)

    monkeypatch.setattr(settings, "SSO_STATE_SECRET", "x" * 32)
    monkeypatch.setattr(settings, "SSO_PROVIDERS_SEED", "")
    assert validate_sso_settings() == []

    monkeypatch.setattr(settings, "SSO_ENABLED", False)
    monkeypatch.setattr(settings, "SSO_STATE_SECRET", "")
    assert validate_sso_settings() == []
