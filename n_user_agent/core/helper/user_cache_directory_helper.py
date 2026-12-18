from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path


def getUserCacheDirectoryPath(
    applicationNameStr: str,
    platformStr: str | None = None,
    environmentMap: Mapping[str, str] | None = None,
    homeDirectoryPath: Path | None = None,
) -> Path:
    """The per-user cache folder for an application on this operating system.

    macOS uses ~/Library/Caches, Windows uses %LOCALAPPDATA%, and other systems
    use $XDG_CACHE_HOME or ~/.cache.
    """
    platformStr = sys.platform if platformStr is None else platformStr
    environmentMap = os.environ if environmentMap is None else environmentMap
    homeDirectoryPath = Path.home() if homeDirectoryPath is None else homeDirectoryPath

    if platformStr == "darwin":
        baseDirectoryPath = homeDirectoryPath / "Library" / "Caches"
    elif platformStr.startswith(("win", "cygwin")):
        localAppDataStr = environmentMap.get("LOCALAPPDATA", "").strip()
        baseDirectoryPath = (
            Path(localAppDataStr) if localAppDataStr else homeDirectoryPath / "AppData" / "Local"
        )
    else:
        xdgCacheHomeStr = environmentMap.get("XDG_CACHE_HOME", "").strip()
        baseDirectoryPath = Path(xdgCacheHomeStr) if xdgCacheHomeStr else homeDirectoryPath / ".cache"

    return baseDirectoryPath / applicationNameStr
