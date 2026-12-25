"""Pytest 全局配置。

固定认证开关，避免本地 .env 的部署策略影响既有用例。
"""

import os

os.environ.setdefault("AUTH_ALLOW_REGISTRATION", "true")
