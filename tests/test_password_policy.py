"""统一口令强度策略测试。"""

import pytest

from deepclaw.web_backend.auth.password_policy import validate_password_strength


@pytest.mark.parametrize(
    "password",
    [
        "password2026",
        "abcdefgh",
        "P@ssw0rd2026",
        "Abcdefghij1!",
        "Admin-Test-2026",
        "A1!aaaaaa",
        "A1!bbbbbb",
    ],
)
def test_rejects_weak_passwords(password):
    """验证常见弱口令、连续字符和低变化口令被拒绝。

    Args:
        password: 待校验口令。
    """
    with pytest.raises(ValueError):
        validate_password_strength(password, username="admin")


@pytest.mark.parametrize(
    "password",
    [
        "S3cure!Tst2026",
        "N7!rQ2#vLm8@",
        "深蓝!Graph2026A",
    ],
)
def test_accepts_strong_passwords(password):
    """验证满足长度和字符类别要求的口令被接受。

    Args:
        password: 待校验口令。
    """
    validate_password_strength(password, username="operation-user")


def test_rejects_username_inside_password():
    """验证包含账号名的口令被拒绝。"""

    with pytest.raises(ValueError, match="账号名"):
        validate_password_strength("SecProbe!2026Aa", username="secprobe")


def test_new_admin_bootstrap_rejects_weak_password():
    """验证新建自举管理员时拒绝弱口令。"""
    import asyncio

    from deepclaw.web_backend.auth.service import AuthService
    from deepclaw.web_backend.auth.store import AuthStore

    service = AuthService(
        store=AuthStore("sqlite:///:memory:"),
        admin_username="admin",
        admin_password="password2026",
        token_expire_days=1,
    )
    with pytest.raises(ValueError):
        asyncio.run(service.bootstrap_admin_if_needed())
