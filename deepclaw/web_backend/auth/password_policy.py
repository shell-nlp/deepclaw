"""统一口令强度校验。"""

from __future__ import annotations

import re
import unicodedata

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128
_COMMON_TERMS = {
    "admin",
    "administrator",
    "business",
    "changeme",
    "deepclaw",
    "letmein",
    "password",
    "qwerty",
    "talkweb",
    "welcome",
}
_SEQUENTIAL_RUNS = (
    "0123456789",
    "9876543210",
    "abcdefghijklmnopqrstuvwxyz",
    "zyxwvutsrqponmlkjihgfedcba",
)
_LEET_TRANSLATION = str.maketrans(
    {
        "@": "a",
        "$": "s",
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
    }
)


def _normalized_words(value: str) -> str:
    """返回用于弱口令比对的字母数字小写文本。

    Args:
        value: 原始口令或用户名。
    """
    return "".join(character for character in unicodedata.normalize("NFKC", value).lower() if character.isalnum())


def _contains_sequential_run(value: str) -> bool:
    """判断口令是否包含至少六位连续字符。

    Args:
        value: 原始口令。
    """
    lowered = unicodedata.normalize("NFKC", value).lower()
    for sequence in _SEQUENTIAL_RUNS:
        for index in range(len(sequence) - 5):
            if sequence[index : index + 6] in lowered:
                return True
    return False


def _character_class_count(password: str) -> int:
    """统计口令包含的字符类别数量。

    Args:
        password: 原始口令。
    """
    return sum(
        (
            any(character.islower() for character in password),
            any(character.isupper() for character in password),
            any(character.isdigit() for character in password),
            any(not character.isalnum() for character in password),
        )
    )


def validate_password_strength(password: str, *, username: str | None = None) -> None:
    """校验口令是否满足统一安全策略。

    Args:
        password: 待校验的明文口令。
        username: 可选的账号名，用于拒绝包含账号名的口令。

    Raises:
        ValueError: 口令为空、长度不符、字符类别不足、包含常见弱词、
            连续字符或账号名时抛出。
    """
    if not password:
        raise ValueError("密码不能为空。")
    if password != password.strip():
        raise ValueError("密码首尾不能包含空白字符。")
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"密码至少需要 {PASSWORD_MIN_LENGTH} 个字符。")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"密码不能超过 {PASSWORD_MAX_LENGTH} 个字符。")
    if _character_class_count(password) < 3:
        raise ValueError("密码必须包含大写字母、小写字母、数字和特殊字符中的至少三类。")

    normalized = _normalized_words(password)
    leet_normalized = _normalized_words(password.translate(_LEET_TRANSLATION))
    candidate_terms = {normalized}
    candidate_terms.add(re.sub(r"(?:19|20)\d{2}$", "", normalized))
    candidate_terms.add(re.sub(r"(?:19|20)\d{2}$", "", leet_normalized))
    if any(term in candidate for candidate in candidate_terms for term in _COMMON_TERMS):
        raise ValueError("密码包含常见弱口令或产品相关词，请更换。")
    if _contains_sequential_run(password):
        raise ValueError("密码不能包含连续数字或连续字母。")
    if len(set(password)) < 6:
        raise ValueError("密码字符重复度过高，请增加字符变化。")

    normalized_username = _normalized_words(username or "")
    if len(normalized_username) >= 3 and normalized_username in leet_normalized:
        raise ValueError("密码不能包含账号名。")
