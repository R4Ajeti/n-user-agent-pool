from __future__ import annotations

import re
from typing import TypeGuard

from n_user_agent.core.constant.chrome_user_agent_pool_constant import CHROME_USER_AGENT_TEMPLATE_STR
from n_user_agent.core.helper.dotted_version_format_helper import (
    DOTTED_VERSION_PATTERN_STR,
    isValidDottedVersion,
)


_CHROME_VERSION_PATTERN = re.compile(rf"\bChrome/({DOTTED_VERSION_PATTERN_STR})\b")
# Exactly what the template produces. The platform part is printable ASCII without
# parentheses, so a value read from a shared cache cannot carry a line break or an
# extra field.
_CHROME_USER_AGENT_PATTERN = re.compile(
    re.escape(CHROME_USER_AGENT_TEMPLATE_STR)
    .replace(re.escape("{platformFragment}"), r"([\x20-\x27\x2a-\x7e]+)")
    .replace(re.escape("{chromeVersion}"), f"({DOTTED_VERSION_PATTERN_STR})")
)


def buildChromeUserAgent(chromeVersionStr: str, platformFragmentStr: str) -> str:
    if not isValidDottedVersion(chromeVersionStr):
        raise ValueError(f"Invalid Chrome version: {chromeVersionStr!r}")

    if not isinstance(platformFragmentStr, str) or not platformFragmentStr.strip():
        raise ValueError("Platform fragment must be a non-empty string.")

    return CHROME_USER_AGENT_TEMPLATE_STR.format(
        platformFragment=platformFragmentStr.strip(),
        chromeVersion=chromeVersionStr.strip(),
    )


def extractChromeVersionFromUserAgent(userAgentStr: str) -> str | None:
    if not isinstance(userAgentStr, str):
        return None

    matchObject = _CHROME_VERSION_PATTERN.search(userAgentStr)
    return None if matchObject is None else matchObject.group(1)


def isValidChromeUserAgent(userAgentStr: object) -> TypeGuard[str]:
    """True only for a string the Chrome user-agent template could have produced."""
    return (
        isinstance(userAgentStr, str)
        and _CHROME_USER_AGENT_PATTERN.fullmatch(userAgentStr) is not None
    )


def parseChromeUserAgent(userAgentStr: str) -> tuple[str, str] | None:
    """Return the platform fragment and the Chrome version, or None for any other string."""
    matchObject = _CHROME_USER_AGENT_PATTERN.fullmatch(userAgentStr)
    return None if matchObject is None else (matchObject.group(1), matchObject.group(2))


def getDesktopPlatformFamily(userAgentStr: str) -> str:
    if not isinstance(userAgentStr, str):
        return "Unknown"

    if "Windows NT" in userAgentStr:
        return "Windows"

    if "Macintosh;" in userAgentStr:
        return "macOS"

    if "Linux" in userAgentStr or "X11;" in userAgentStr:
        return "Linux"

    return "Unknown"
