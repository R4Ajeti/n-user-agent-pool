"""Read an HTTP response body and the lifetime its server gives it."""

from __future__ import annotations

import gzip
import zlib
from collections.abc import Mapping
from typing import Any


def readHttpResponseBody(responseObject: Any) -> bytes:
    """Read the whole body and undo gzip. A damaged gzip body raises ``OSError``."""
    bodyByte = responseObject.read()
    encodingStr = responseObject.headers.get("Content-Encoding") or ""
    if encodingStr.strip().lower() != "gzip":
        return bodyByte

    try:
        return gzip.decompress(bodyByte)
    except (EOFError, zlib.error) as exc:
        raise gzip.BadGzipFile("The gzip response body is damaged.") from exc


def getHttpResponseFreshSecond(headerMap: Mapping[str, str]) -> int:
    """Seconds a response may be reused: ``max-age`` minus ``Age`` (RFC 9111).

    Zero when the server forbids reuse or gives no usable ``max-age``.
    """
    directiveMap: dict[str, str] = {}
    for directiveStr in (headerMap.get("Cache-Control") or "").split(","):
        nameStr, _, valueStr = directiveStr.partition("=")
        directiveMap[nameStr.strip().lower()] = valueStr.strip().strip('"')

    if "no-store" in directiveMap or "no-cache" in directiveMap:
        return 0

    return max(
        0,
        _parseSecond(directiveMap.get("max-age")) - _parseSecond(headerMap.get("Age")),
    )


def _parseSecond(valueStr: str | None) -> int:
    cleanValueStr = (valueStr or "").strip()
    return int(cleanValueStr) if cleanValueStr.isdecimal() else 0
