"""沙箱资源命名工具。"""

import hashlib
import re

_SANDBOX_NAME_MAX_LENGTH = 63
_SANDBOX_NAME_HASH_LENGTH = 8


def build_sandbox_volume_name(prefix: str, user_id: str) -> str:
    """构造符合资源命名约束的 volume 名称，并通过哈希避免不同用户清洗后重名。

    Args:
        prefix: 资源名前缀，例如 deepclaw。
        user_id: 用户标识。

    Returns:
        长度受限、仅含小写字母数字和连字符的资源名。
    """
    normalized_prefix = re.sub(r"[^a-z0-9-]+", "-", prefix.lower()).strip("-") or "sandbox"
    normalized_user = re.sub(r"[^a-z0-9-]+", "-", user_id.lower()).strip("-") or "user"
    digest = hashlib.sha1(user_id.encode("utf-8")).hexdigest()[:_SANDBOX_NAME_HASH_LENGTH]

    available = _SANDBOX_NAME_MAX_LENGTH - len(digest) - 2
    prefix_max_length = max(1, available - 2)
    trimmed_prefix = normalized_prefix[:prefix_max_length].rstrip("-") or "sandbox"
    user_max_length = max(1, available - len(trimmed_prefix) - 1)
    trimmed_user = normalized_user[:user_max_length].rstrip("-") or "user"
    return f"{trimmed_prefix}-{trimmed_user}-{digest}"
