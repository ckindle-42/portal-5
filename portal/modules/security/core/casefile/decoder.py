"""Deterministic decoding for command payloads in casefile evidence rows."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

_POWERSHELL = re.compile(r"(?i)(?:^|\s)-(?:enc|encodedcommand)\s+[\"']?([A-Za-z0-9+/]+={0,2})")
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/=])([A-Za-z0-9+/]{20,}={0,2})(?![A-Za-z0-9+/=])")
_HEX = re.compile(r"(?<![A-Fa-f0-9])([A-Fa-f0-9]{12,})(?![A-Fa-f0-9])")


def _printable(value: str) -> bool:
    if not value:
        return False
    visible = sum(32 <= ord(char) <= 126 or char in "\r\n\t" for char in value)
    if visible / len(value) < 0.85:
        return False
    return any("a" <= char.lower() <= "z" for char in value)


def _utf16le_plausible(raw: bytes) -> bool:
    """True when raw looks like ASCII-range UTF-16LE (high bytes mostly NUL)."""
    if len(raw) < 4 or len(raw) % 2:
        return False
    high = raw[1::2]
    return high.count(0) / len(high) >= 0.6


def _base64_bytes(value: str) -> bytes | None:
    try:
        token = value + "=" * (-len(value) % 4)
        return base64.b64decode(token, validate=True)
    except (binascii.Error, ValueError):
        return None


def _decode_base64(value: str) -> tuple[str, str] | None:
    if re.fullmatch(r"[A-Fa-f0-9]+", value):
        return None
    raw = _base64_bytes(value)
    if not raw:
        return None
    for encoding, codec in (("base64_utf8", "utf-8"), ("base64_utf16le", "utf-16le")):
        if codec == "utf-16le" and not _utf16le_plausible(raw):
            continue
        try:
            decoded = raw.decode(codec).strip("\x00\r\n\t ")
        except UnicodeDecodeError:
            continue
        if _printable(decoded):
            return encoding, decoded[:500]
    return None


def decode_cell(value: str) -> dict[str, str] | None:
    """Return the first printable command decoding found in a single evidence cell."""
    powershell = _POWERSHELL.search(value)
    if powershell:
        raw = _base64_bytes(powershell.group(1))
        if raw and _utf16le_plausible(raw):
            try:
                decoded = raw.decode("utf-16le").strip("\x00\r\n\t ")
            except UnicodeDecodeError:
                decoded = ""
            if _printable(decoded):
                return {"encoding": "powershell_base64_utf16le", "decoded_text": decoded[:500]}
    for match in _BASE64.finditer(value):
        decoded_value = _decode_base64(match.group(1))
        if decoded_value:
            return {"encoding": decoded_value[0], "decoded_text": decoded_value[1]}
    for match in _HEX.finditer(value):
        token = match.group(1)
        if len(token) % 2:
            continue
        try:
            decoded = bytes.fromhex(token).decode("utf-8").strip("\x00\r\n\t ")
        except (UnicodeDecodeError, ValueError):
            continue
        if _printable(decoded):
            return {"encoding": "hex_utf8", "decoded_text": decoded[:500]}
    return None


def decode_row(row: dict[str, Any]) -> tuple[str, dict[str, str]] | None:
    """Return the first decodable string field and its field name."""
    for field, value in row.items():
        if isinstance(value, str):
            decoded = decode_cell(value)
            if decoded:
                return str(field), decoded
    return None
