"""把 Markdown 里的平台图片链接解析为字节，并转成 base64 data URI。

Markdown 报告和 Word 报告里的图表链接是 `/api/charts/<文件名>` 这类站内地址，
浏览器预览或 Word 打开时无法离线取得图片。生成文件时统一把站内图片内联，
Markdown 写入 data URI，Word 直接嵌入图片。
"""

import asyncio
import base64
import re
from collections.abc import Mapping
from urllib.parse import urlparse

from loguru import logger

from deepclaw.middleware.chart.storage import read_chart_png
from deepclaw.middleware.files.service import get_file_service

IMAGE_PATTERN = re.compile(
    r"!\[(?P<alt>[^\]]*)\]\((?P<url><[^>]+>|[^)\s]+)(?:\s+\"[^\"]*\")?\)"
)
DATA_URI_PATTERN = re.compile(r"^data:(?P<mime>[\w.+-]+/[\w.+-]+);base64,(?P<data>.+)$", re.DOTALL)
CHART_PATH_PATTERN = re.compile(r"^/api/charts/(?P<file_name>[^/]+)$")
FILE_PATH_PATTERN = re.compile(r"^/api/files/(?P<file_id>[^/]+)/download$")
# 单张内联图片上限，避免 Markdown 报告被 base64 撑到几十 MB。
MAX_INLINE_IMAGE_BYTES = 8 * 1024 * 1024


def image_mime_type(data: bytes) -> str:
    """按文件头识别图片类型。

    Args:
        data: 图片字节。

    Returns:
        可用的 MIME 类型；无法识别时返回 application/octet-stream。
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def to_data_uri(data: bytes) -> str:
    """把图片字节编码为 data URI。

    Args:
        data: 图片字节。

    Returns:
        Markdown 和 HTML 都可直接使用的 data URI。
    """
    return f"data:{image_mime_type(data)};base64,{base64.b64encode(data).decode('ascii')}"


def markdown_image_urls(markdown: str) -> list[str]:
    """按出现顺序返回 Markdown 中的图片地址（去重）。

    Args:
        markdown: Markdown 正文。

    Returns:
        图片地址列表。
    """
    urls: list[str] = []
    for match in IMAGE_PATTERN.finditer(markdown):
        url = match.group("url").strip("<>")
        if url and url not in urls:
            urls.append(url)
    return urls


async def _load_image(url: str, owner: str) -> bytes | None:
    """读取一个 Markdown 图片地址对应的字节。

    Args:
        url: 图片地址，支持 data URI、图表地址和聊天文件下载地址。
        owner: 当前账号，聊天文件按归属校验。

    Returns:
        图片字节；不是站内图片、读取失败或超过大小时返回 None。
    """
    if url.startswith("data:"):
        match = DATA_URI_PATTERN.match(url)
        if match is None:
            return None
        try:
            data = base64.b64decode(match.group("data"), validate=False)
        except (ValueError, TypeError):
            return None
        return data if len(data) <= MAX_INLINE_IMAGE_BYTES else None

    path = urlparse(url).path
    try:
        chart_match = CHART_PATH_PATTERN.fullmatch(path)
        if chart_match is not None:
            data = await asyncio.to_thread(read_chart_png, chart_match.group("file_name"))
            return data if len(data) <= MAX_INLINE_IMAGE_BYTES else None

        file_match = FILE_PATH_PATTERN.fullmatch(path)
        if file_match is not None:
            service = get_file_service()
            record = await service.get(owner, file_match.group("file_id"))
            data = await service.download(record)
            return data if len(data) <= MAX_INLINE_IMAGE_BYTES else None
    except (LookupError, ValueError, FileNotFoundError) as exc:
        logger.warning("内联 Markdown 图片失败: url={}, error={}", url, repr(exc))
        return None
    return None


async def collect_markdown_images(markdown: str, owner: str) -> dict[str, bytes]:
    """解析 Markdown 中所有可内联图片，返回地址到字节的映射。

    Args:
        markdown: Markdown 正文。
        owner: 当前账号，聊天文件按归属校验。

    Returns:
        图片地址到图片字节的映射；无法解析的地址不会出现在其中。
    """
    images: dict[str, bytes] = {}
    for url in markdown_image_urls(markdown):
        data = await _load_image(url, owner)
        if data is not None:
            images[url] = data
    return images


def inline_markdown_images(markdown: str, images: Mapping[str, bytes]) -> str:
    """把 Markdown 中已解析的图片链接替换成 base64 data URI。

    Args:
        markdown: Markdown 正文。
        images: 图片地址到图片字节的映射。

    Returns:
        替换后的 Markdown；未解析的地址保持原样。
    """

    def _replace(match: re.Match[str]) -> str:
        """替换单个 Markdown 图片。

        Args:
            match: 图片匹配结果。

        Returns:
            带 data URI 的 Markdown 图片标记。
        """
        url = match.group("url").strip("<>")
        data = images.get(url)
        if data is None:
            return match.group(0)
        alt = match.group("alt")
        return f"![{alt}]({to_data_uri(data)})"

    return IMAGE_PATTERN.sub(_replace, markdown)
