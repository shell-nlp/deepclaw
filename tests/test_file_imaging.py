"""Markdown/Word 图片内联测试。"""

from __future__ import annotations

import asyncio
import base64
from io import BytesIO
from zipfile import ZipFile


from deepclaw.middleware.files import images as images_module
from deepclaw.middleware.files.formats import generate_docx, generate_pdf
from deepclaw.middleware.files.images import (
    collect_markdown_images,
    inline_markdown_images,
    to_data_uri,
)

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def test_collect_markdown_images_resolves_chart_url(monkeypatch) -> None:
    """验证图表链接会按文件名读取图片字节。

    Args:
        monkeypatch: pytest 补丁工具。
    """
    monkeypatch.setattr(images_module, "read_chart_png", lambda file_name: PNG_BYTES)

    images = asyncio.run(collect_markdown_images("![](/api/charts/1_ab.png)", "user-1"))

    assert images == {"/api/charts/1_ab.png": PNG_BYTES}


def test_collect_markdown_images_resolves_chat_file_url(monkeypatch) -> None:
    """验证聊天文件下载链接会按归属读取图片字节。

    Args:
        monkeypatch: pytest 补丁工具。
    """

    class FakeService:
        """只返回固定图片字节的文件服务替身。"""

        async def get(self, owner: str, file_id: str) -> object:
            """记录归属并返回占位记录。

            Args:
                owner: 当前账号。
                file_id: 文件 ID。
            """
            assert (owner, file_id) == ("user-1", "abc")
            return object()

        async def download(self, record: object) -> bytes:
            """返回固定图片字节。

            Args:
                record: 文件记录。
            """
            return PNG_BYTES

    monkeypatch.setattr(images_module, "get_file_service", lambda: FakeService())

    images = asyncio.run(collect_markdown_images("![](/api/files/abc/download)", "user-1"))

    assert images == {"/api/files/abc/download": PNG_BYTES}


def test_collect_markdown_images_decodes_existing_data_uri() -> None:
    """验证已内联的 data URI 可以还原成字节，便于再次导出 Word。

    Args:
        无。
    """
    markdown = f"![]({to_data_uri(PNG_BYTES)})"

    images = asyncio.run(collect_markdown_images(markdown, "user-1"))

    assert list(images.values()) == [PNG_BYTES]


def test_inline_markdown_images_replaces_only_resolved_urls() -> None:
    """验证已解析的图片换成 data URI，外部地址保持原样。

    Args:
        无。
    """
    markdown = "![图表](/api/charts/1_ab.png) 与 ![外链](https://example.com/x.png)"

    result = inline_markdown_images(markdown, {"/api/charts/1_ab.png": PNG_BYTES})

    assert "data:image/png;base64," in result
    assert "https://example.com/x.png" in result


def test_generate_pdf_preserves_markdown_text_and_resolved_image(monkeypatch) -> None:
    """验证 PDF 转换输入保留图片，并校验最终返回有效 PDF。

    Args:
        monkeypatch: pytest 补丁工具。
    """

    from types import SimpleNamespace
    from pathlib import Path

    from deepclaw.middleware.files import formats as formats_module

    captured: dict[str, bytes] = {}

    def fake_run(command, **kwargs):
        """读取待转换 DOCX 并写出最小 PDF。

        Args:
            command: LibreOffice 命令参数。
            kwargs: 子进程参数。
        """

        source = Path(command[-1])
        with ZipFile(source) as archive:
            captured["has_image"] = any(name.startswith("word/media/") for name in archive.namelist())
        source.with_suffix(".pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(formats_module, "find_soffice", lambda: Path("soffice"))
    monkeypatch.setattr(formats_module.subprocess, "run", fake_run)

    data = generate_pdf(
        "## 经营报告\n\n![](/api/charts/1_ab.png)\n",
        {"/api/charts/1_ab.png": PNG_BYTES},
    )

    assert captured["has_image"] is True
    assert data.startswith(b"%PDF-")

def test_generate_docx_embeds_resolved_image() -> None:
    """验证 Word 导出会把图片嵌入文档而不是保留链接文本。

    Args:
        无。
    """
    data = generate_docx(
        "## 报告\n\n![](/api/charts/1_ab.png)\n",
        {"/api/charts/1_ab.png": PNG_BYTES},
    )

    with ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()

    assert any(name.startswith("word/media/") for name in names)
