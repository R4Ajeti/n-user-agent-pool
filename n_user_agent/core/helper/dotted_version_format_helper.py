from __future__ import annotations

import re
from collections.abc import Iterable
from typing import TypeGuard


# Three or four parts of at most ten digits each: enough for any 32-bit number, and
# far below the length at which int() refuses to convert a string.
DOTTED_VERSION_PATTERN_STR = r"[0-9]{1,10}(?:\.[0-9]{1,10}){2,3}"
_DOTTED_VERSION_PATTERN = re.compile(DOTTED_VERSION_PATTERN_STR)


def isValidDottedVersion(value: object) -> TypeGuard[str]:
    return (
        isinstance(value, str)
        and _DOTTED_VERSION_PATTERN.fullmatch(value.strip()) is not None
    )


def getDottedVersionSortKey(versionStr: str) -> tuple[int, int, int, int]:
    if not isValidDottedVersion(versionStr):
        raise ValueError(f"Invalid dotted version: {versionStr!r}")

    return _parseDottedVersion(versionStr)


def uniqueValidDottedVersionList(versionList: Iterable[object]) -> list[str]:
    return list(
        dict.fromkeys(
            version.strip() for version in versionList if isValidDottedVersion(version)
        )
    )


def sortDottedVersionList(
    versionList: Iterable[object],
    reverseBool: bool = True,
) -> list[str]:
    cleanVersionList = uniqueValidDottedVersionList(versionList)
    return sorted(cleanVersionList, key=_parseDottedVersion, reverse=reverseBool)


def _parseDottedVersion(validVersionStr: str) -> tuple[int, int, int, int]:
    major, minor, build, *patchList = map(int, validVersionStr.split("."))
    return major, minor, build, patchList[0] if patchList else 0
