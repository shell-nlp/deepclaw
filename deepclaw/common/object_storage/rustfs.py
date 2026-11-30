from __future__ import annotations

from deepclaw.common.object_storage.minio import MinioObjectStorage


class RustfsObjectStorage(MinioObjectStorage):
    """基于 RustFS S3 兼容协议的对象存储实现。"""

    def __init__(
        self,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
    ):
        """使用 RustFS 显式配置初始化 S3 客户端。

        Args:
            endpoint_url: RustFS S3 服务地址。
            access_key: 访问密钥。
            secret_key: 私密密钥。
        """
        super().__init__(
            endpoint_url=endpoint_url,
            access_key=access_key,
            secret_key=secret_key,
        )
