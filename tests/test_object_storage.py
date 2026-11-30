"""对象存储抽象与本地、MinIO、RustFS 配置测试。"""

from types import SimpleNamespace

import pytest

from deepclaw.common.object_storage import (
    LocalObjectStorage,
    ObjectStoragePDFReader,
    create_object_storage,
)
from deepclaw.common.object_storage.minio import MinioObjectStorage
from deepclaw.common.object_storage.rustfs import RustfsObjectStorage


def test_local_object_storage_uses_bucket_and_file_path(tmp_path):
    """本地实现按 root/bucket/file_path 写入、读取和删除。"""
    storage = LocalObjectStorage(tmp_path)
    storage.put_bytes(
        "knowledge-bases",
        "user_1/kb_1/document.pdf",
        b"pdf-bytes",
        content_type="application/pdf",
    )

    assert (tmp_path / "knowledge-bases" / "user_1" / "kb_1" / "document.pdf").read_bytes() == b"pdf-bytes"
    assert storage.exists("knowledge-bases", "user_1/kb_1/document.pdf")
    assert storage.get_bytes("knowledge-bases", "user_1/kb_1/document.pdf") == b"pdf-bytes"

    storage.delete_object("knowledge-bases", "user_1/kb_1/document.pdf")
    assert not storage.exists("knowledge-bases", "user_1/kb_1/document.pdf")


def test_local_object_storage_rejects_path_escape(tmp_path):
    """本地实现拒绝越出根目录的对象路径。"""
    storage = LocalObjectStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.put_bytes("knowledge-bases", "../outside.pdf", b"bad")


def test_local_object_storage_lists_prefixed_objects(tmp_path):
    """本地实现按前缀列出对象键。"""
    storage = LocalObjectStorage(tmp_path)
    storage.put_bytes("chart-assets", "charts/a.png", b"a")
    storage.put_bytes("chart-assets", "charts/nested/b.png", b"b")
    storage.put_bytes("chart-assets", "other/c.png", b"c")

    assert storage.list_objects("chart-assets", "charts/") == [
        "charts/a.png",
        "charts/nested/b.png",
    ]


def test_create_object_storage_defaults_to_local(tmp_path):
    """未显式选择远端对象存储时使用本地实现。"""
    storage = create_object_storage(
        SimpleNamespace(
            OBJECT_STORAGE_PROVIDER="local",
            LOCAL_STORAGE_ROOT=str(tmp_path),
        )
    )
    assert isinstance(storage, LocalObjectStorage)


def test_create_object_storage_requires_complete_minio_config():
    """启用 MinIO 时缺少连接参数应立即失败。"""
    with pytest.raises(ValueError):
        create_object_storage(
            SimpleNamespace(
                OBJECT_STORAGE_PROVIDER="minio",
                MINIO_ENDPOINT_URL="",
                MINIO_ACCESS_KEY="",
                MINIO_SECRET_KEY="",
                MINIO_SERVICE_ADDRESSES="",
            )
        )


def test_create_object_storage_selects_rustfs(monkeypatch):
    """RustFS 使用独立配置创建 S3 兼容实现。"""
    calls = {}

    class FakeRustfsStorage:
        """记录 RustFS 构造参数的测试替身。"""

        def __init__(self, *, endpoint_url, access_key, secret_key):
            """保存传入的 RustFS 连接参数。

            Args:
                endpoint_url: RustFS S3 服务地址。
                access_key: 访问密钥。
                secret_key: 私密密钥。
            """
            calls.update(
                endpoint_url=endpoint_url,
                access_key=access_key,
                secret_key=secret_key,
            )

    monkeypatch.setattr(
        "deepclaw.common.object_storage.rustfs.RustfsObjectStorage",
        FakeRustfsStorage,
    )
    storage = create_object_storage(
        SimpleNamespace(
            OBJECT_STORAGE_PROVIDER="rustfs",
            RUSTFS_ENDPOINT_URL="http://rustfs:9000",
            RUSTFS_ACCESS_KEY="access",
            RUSTFS_SECRET_KEY="secret",
            RUSTFS_SERVICE_ADDRESSES="",
        )
    )
    assert isinstance(storage, FakeRustfsStorage)
    assert calls == {
        "endpoint_url": "http://rustfs:9000",
        "access_key": "access",
        "secret_key": "secret",
    }


def test_create_object_storage_requires_complete_rustfs_config():
    """启用 RustFS 时缺少连接参数应立即失败。"""
    with pytest.raises(ValueError, match="RUSTFS_ENDPOINT_URL"):
        create_object_storage(
            SimpleNamespace(
                OBJECT_STORAGE_PROVIDER="rustfs",
                RUSTFS_ENDPOINT_URL="",
                RUSTFS_ACCESS_KEY="",
                RUSTFS_SECRET_KEY="",
                RUSTFS_SERVICE_ADDRESSES="",
            )
        )


def test_object_storage_implementations_inherit_base():
    """本地、MinIO 和 RustFS 实现都显式继承统一抽象。"""
    from deepclaw.common.object_storage.base import ObjectStorage

    assert issubclass(LocalObjectStorage, ObjectStorage)
    assert issubclass(MinioObjectStorage, ObjectStorage)
    assert issubclass(RustfsObjectStorage, ObjectStorage)


def test_object_storage_reader_loads_file_name_and_bytes(tmp_path):
    """文档读取器通过对象存储端口加载文件。"""
    storage = LocalObjectStorage(tmp_path)
    storage.put_bytes("knowledge-bases", "user_1/kb_1/document.pdf", b"content")
    loaded = ObjectStoragePDFReader(storage).load(
        "knowledge-bases", "user_1/kb_1/document.pdf"
    )
    assert loaded.file_name == "document.pdf"
    assert loaded.file_bytes == b"content"
