"""Shared source-image resolution for mflux and video-mlx MCP tools."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import hashlib
import ipaddress
import logging
import os
import re
import socket
import uuid
from pathlib import Path
from typing import Any

import httpx

from portal.platform.mcp_host import assert_public_http_url, resolve_upload_path
from portal.platform.mcp_host.eval_scope import (
    ATTACHED_IMAGES,
    ATTACHED_UPLOADS,
    MAX_ATTACHED_IMAGE_CHARS,
    REQUEST_ID,
)
from portal.platform.mcp_host.workspace import get_generated_dir

logger = logging.getLogger(__name__)

_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"})
_MAX_DOWNLOAD_BYTES = 24 * 2**20
_FILE_URL_ID_RE = re.compile(r"/files/([^/]+)/")
_UUID_PREFIX_RE = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}_", re.IGNORECASE)


def unlink_quiet(path: Path | None) -> None:
    """Remove a staged temporary source image if present."""
    if path is not None:
        with contextlib.suppress(OSError):
            path.unlink()


def pixel_sha256(source: Any) -> str:
    """Fingerprint of a picture's size and pixels, the same however the file is encoded."""
    from PIL import Image

    with Image.open(source) as image:
        rgb = image.convert("RGB")
        return hashlib.sha256(f"{rgb.width}x{rgb.height}:".encode() + rgb.tobytes()).hexdigest()


def _is_image_file(path: Path) -> bool:
    if path.suffix.lower() in _IMAGE_SUFFIXES:
        return True
    try:
        with path.open("rb") as fh:
            head = fh.read(16)
    except OSError:
        return False
    return (
        head.startswith(b"\x89PNG\r\n\x1a\n")
        or head.startswith(b"\xff\xd8\xff")
        or head.startswith((b"GIF87a", b"GIF89a", b"BM", b"II*\x00", b"MM\x00*"))
        or (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    )


def _display_name(path: Path) -> str:
    return _UUID_PREFIX_RE.sub("", path.name)


def _write_temp_image(category: str, data: bytes) -> Path:
    if not data:
        raise ValueError("Source image is empty")
    dst = get_generated_dir(category) / f"src_{uuid.uuid4().hex[:8]}.png"
    dst.write_bytes(data)
    return dst


def _decode_data_image_url(url: str) -> bytes:
    if not url.startswith("data:image/") or ";base64," not in url:
        raise ValueError("Inline image must be a base64 data:image/... URL")
    if len(url) > MAX_ATTACHED_IMAGE_CHARS:
        raise ValueError("Inline image exceeds the maximum supported size")
    _, payload = url.split(";base64,", 1)
    try:
        raw = base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Could not decode inline image data: {exc}") from exc
    if not raw:
        raise ValueError("Inline image data is empty")
    return raw


async def _public_address(url: httpx.URL) -> str:
    """One public address for the URL's host; the caller connects to exactly this one."""
    infos = await asyncio.get_running_loop().getaddrinfo(url.host, None, type=socket.SOCK_STREAM)
    for info in infos:
        address = str(info[4][0]).split("%")[0]
        if not ipaddress.ip_address(address).is_global:
            raise ValueError(f"Could not download image from {str(url)!r}: not a public address")
    return str(infos[0][4][0])


async def _fetch_http_image(url: str, category: str) -> Path:
    assert_public_http_url(url)
    try:
        parsed = httpx.URL(url)
        # Connect to the checked address itself: the name is never looked up a second time.
        pinned = parsed.copy_with(host=await _public_address(parsed))
        headers = {"Host": parsed.netloc.decode("ascii"), "Accept-Encoding": "identity"}
        async with (
            httpx.AsyncClient(timeout=30.0, trust_env=False) as client,
            client.stream(
                "GET", pinned, headers=headers, extensions={"sni_hostname": parsed.host}
            ) as resp,
        ):
            resp.raise_for_status()
            if resp.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError(f"Image at {url!r} was sent compressed, which is not accepted")
            chunks = bytearray()
            async for chunk in resp.aiter_raw():
                chunks += chunk
                if len(chunks) > _MAX_DOWNLOAD_BYTES:
                    raise ValueError(
                        f"Image at {url!r} is larger than {_MAX_DOWNLOAD_BYTES // 2**20} MB"
                    )
            data = bytes(chunks)
    except (OSError, httpx.InvalidURL) as exc:
        raise ValueError(f"Could not download image from {url!r}: {exc}") from exc
    except httpx.HTTPStatusError as exc:
        reason = exc.response.reason_phrase or "HTTP error"
        raise ValueError(
            f"Could not download image from {url!r}: HTTP {exc.response.status_code} {reason}"
        ) from exc
    except httpx.RequestError as exc:
        raise ValueError(f"Could not download image from {url!r}: {exc}") from exc
    if not data:
        raise ValueError(f"Image download from {url!r} returned an empty response")
    return _write_temp_image(category, data)


def _attached_upload_images() -> list[tuple[str, Path]]:
    items: list[tuple[str, Path]] = []
    for uid in ATTACHED_UPLOADS.get():
        resolved = resolve_upload_path(uid)
        if resolved is not None and resolved.is_file() and _is_image_file(resolved):
            items.append((uid, resolved))
    return items


def _match_attached_upload(ref: str, uploads: list[tuple[str, Path]]) -> list[tuple[str, Path]]:
    url_match = _FILE_URL_ID_RE.search(ref)
    target = url_match.group(1) if url_match else os.path.basename(ref)
    if not target:
        return []
    exact = [
        (uid, path)
        for uid, path in uploads
        if target in (uid, path.name, _display_name(path))
        or path.name.endswith(f"_{target}")
        or uid.startswith(target)
    ]
    return exact


def _select_attached_image(category: str, *, unmatched_ref: str = "") -> Path:
    uploads = _attached_upload_images()
    inlines = ATTACHED_IMAGES.get()
    if uploads:
        if len(uploads) == 1:
            if unmatched_ref:
                logger.info(
                    "Unmatched image_url %r resolved to sole attached upload %r",
                    unmatched_ref,
                    _display_name(uploads[0][1]),
                )
            return _write_temp_image(category, uploads[0][1].read_bytes())
        names = ", ".join(repr(_display_name(path)) for _, path in uploads)
        prefix = f"Image {unmatched_ref!r} was not found among the " if unmatched_ref else ""
        raise ValueError(
            f"{prefix}{len(uploads)} attached images ({names}). "
            "Ask the user which image to use, or pass its file name or id as image_url."
        )
    if inlines:
        if len(inlines) == 1:
            if unmatched_ref:
                logger.info(
                    "Unmatched image_url %r resolved to sole inline attached image",
                    unmatched_ref,
                )
            return _write_temp_image(category, _decode_data_image_url(inlines[0]))
        raise ValueError(
            f"Multiple images ({len(inlines)}) are attached to this message"
            + (f" and {unmatched_ref!r} does not identify which one" if unmatched_ref else "")
            + ". Ask the user which image to use."
        )
    if unmatched_ref:
        raise ValueError(
            f"image_url {unmatched_ref!r} was not found among this request's attachments, "
            "and no image is attached."
        )
    raise ValueError(
        "No attached image found for this request. "
        "Attach an image or pass a public http(s) image_url."
    )


async def fetch_source_image(image_url: str, category: str) -> Path:
    """Resolve a source image URL, data URL, or attachment to a temp file under category."""
    ref = (image_url or "").strip()
    if ref.startswith(("http://", "https://")):
        return await _fetch_http_image(ref, category)
    if ref.startswith("data:image/"):
        return _write_temp_image(category, _decode_data_image_url(ref))
    if not ref:
        return _select_attached_image(category)
    has_request_attachments = bool(ATTACHED_UPLOADS.get() or ATTACHED_IMAGES.get())
    if has_request_attachments:
        uploads = _attached_upload_images()
        matched = _match_attached_upload(ref, uploads)
        if len(matched) == 1:
            return _write_temp_image(category, matched[0][1].read_bytes())
        if len(matched) > 1:
            names = ", ".join(repr(_display_name(path)) for _, path in matched)
            raise ValueError(
                f"Multiple attached images match {ref!r} ({names}). "
                "Ask the user which image to use."
            )
        return _select_attached_image(category, unmatched_ref=ref)
    if REQUEST_ID.get():
        raise ValueError(
            "image_url must be a public http(s) URL or an image attached to this message; "
            f"no image is attached (got {ref!r})."
        )
    resolved = resolve_upload_path(ref)
    if resolved is None:
        raise ValueError(
            f"image_url must be an http(s) URL or an existing upload filename, not: {ref!r}"
        )
    return _write_temp_image(category, resolved.read_bytes())
