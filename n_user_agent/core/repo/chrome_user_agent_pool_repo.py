from __future__ import annotations

import contextlib
import json
import os
import threading
from collections import deque
from pathlib import Path
from typing import Any

from n_log_forge import getLogger

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    CHANNEL_VERSION_MAP_JSON_KEY_STR,
    CORE_LOGGER_NAME_STR,
    MAX_RECORD_COUNT_INT,
    USER_AGENT_LIST_JSON_KEY_STR,
)


logger = getLogger(
    f"{CORE_LOGGER_NAME_STR}.{__name__.removeprefix('n_user_agent.')}"
)


FileStampTuple = tuple[int, int, int]


def _getFileStamp(pathObject: str | os.PathLike[str]) -> FileStampTuple:
    """What tells one state of a file from another without reading it."""
    statResult = os.stat(pathObject)
    return statResult.st_mtime_ns, statResult.st_size, statResult.st_ino


class ChromeUserAgentPoolRepo:
    """Pool state in memory; with ``cacheFilePath``, the user-agent list and the
    channel version map are also kept in that JSON file, so a new process starts
    with the last values any process saved."""

    def __init__(self, cacheFilePath: str | os.PathLike[str] | None = None) -> None:
        self._cacheFilePath = Path(cacheFilePath) if cacheFilePath else None
        self._userAgentList: list[str] = []
        self._lastRandomUserAgentStr: str | None = None
        self._channelVersionMap: dict[str, str] = {}
        self._callTimingDeque: deque[dict[str, object]] = deque(maxlen=MAX_RECORD_COUNT_INT)
        # The stamp and the content of the cache file when it was last read or written.
        self._cacheFileStateTuple: tuple[FileStampTuple | None, dict[str, Any]] = (None, {})
        self._loadCacheFile()

    @property
    def cacheFilePath(self) -> Path | None:
        return self._cacheFilePath

    def saveUserAgentList(self, userAgentList: list[str]) -> None:
        self._userAgentList = list(userAgentList)
        self._writeCacheFileValue(USER_AGENT_LIST_JSON_KEY_STR, self._userAgentList)

    def getUserAgentList(self) -> list[str]:
        return list(self._userAgentList)

    def saveLastRandomUserAgent(self, userAgentStr: str) -> None:
        self._lastRandomUserAgentStr = userAgentStr

    def getLastRandomUserAgent(self) -> str | None:
        return self._lastRandomUserAgentStr

    def saveChannelVersionMap(self, channelVersionMap: dict[str, str]) -> None:
        self._channelVersionMap = dict(channelVersionMap)
        self._writeCacheFileValue(CHANNEL_VERSION_MAP_JSON_KEY_STR, self._channelVersionMap)

    def getChannelVersionMap(self) -> dict[str, str]:
        return dict(self._channelVersionMap)

    def saveCallTiming(self, callTimingDict: dict[str, object]) -> None:
        self._callTimingDeque.append(dict(callTimingDict))

    def getLastCallTiming(self) -> dict[str, object] | None:
        if not self._callTimingDeque:
            return None

        return dict(self._callTimingDeque[-1])

    def getCallTimingList(self) -> list[dict[str, object]]:
        return [dict(callTimingDict) for callTimingDict in self._callTimingDeque]

    def _loadCacheFile(self) -> None:
        cacheDict = self._readCacheFile()
        userAgentListObject = cacheDict.get(USER_AGENT_LIST_JSON_KEY_STR)
        if isinstance(userAgentListObject, list):
            self._userAgentList = [item for item in userAgentListObject if isinstance(item, str)]

        channelVersionMapObject = cacheDict.get(CHANNEL_VERSION_MAP_JSON_KEY_STR)
        if isinstance(channelVersionMapObject, dict):
            self._channelVersionMap = {
                keyStr: valueStr
                for keyStr, valueStr in channelVersionMapObject.items()
                if isinstance(keyStr, str) and isinstance(valueStr, str)
            }

        if self._cacheFilePath is not None:
            logger.debug(
                "Chrome user-agent pool cache file loaded path=%s userAgentCount=%s channelCount=%s",
                self._cacheFilePath,
                len(self._userAgentList),
                len(self._channelVersionMap),
            )

    def _readCacheFile(self) -> dict[str, Any]:
        """Return the cache file's content; the file is read again only after it changed."""
        if self._cacheFilePath is None:
            return {}

        fileStampTuple: FileStampTuple | None = None
        cacheDict: dict[str, Any] = {}
        try:
            # Taken before the read, so a file replaced meanwhile looks changed next time.
            fileStampTuple = _getFileStamp(self._cacheFilePath)
            previousFileStampTuple, previousCacheDict = self._cacheFileStateTuple
            if fileStampTuple == previousFileStampTuple:
                return previousCacheDict

            cacheObject = json.loads(self._cacheFilePath.read_text(encoding="utf-8"))
            if isinstance(cacheObject, dict):
                cacheDict = cacheObject
        except FileNotFoundError:
            fileStampTuple = None
        except (OSError, ValueError) as exc:
            logger.debug(
                "Chrome user-agent pool cache file unreadable path=%s errorType=%s",
                self._cacheFilePath,
                type(exc).__name__,
            )

        self._cacheFileStateTuple = (fileStampTuple, cacheDict)
        return cacheDict

    def _writeCacheFileValue(self, keyStr: str, valueObject: object) -> None:
        if self._cacheFilePath is None:
            return

        # Merge into the file as it is now, so a value another process saved stays.
        cacheDict = self._readCacheFile()
        if cacheDict.get(keyStr) == valueObject:
            return

        # A new dict: the content kept above still describes the file if the save fails.
        cacheDict = {**cacheDict, keyStr: valueObject}
        temporaryPath = self._cacheFilePath.with_name(
            f".{self._cacheFilePath.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            self._cacheFilePath.parent.mkdir(parents=True, exist_ok=True)
            temporaryPath.write_text(json.dumps(cacheDict, indent=2, sort_keys=True), encoding="utf-8")
            # The file keeps this stamp when it is renamed.
            fileStampTuple = _getFileStamp(temporaryPath)
            os.replace(temporaryPath, self._cacheFilePath)
        except OSError as exc:
            logger.debug(
                "Chrome user-agent pool cache file not saved path=%s errorType=%s",
                self._cacheFilePath,
                type(exc).__name__,
            )
            with contextlib.suppress(OSError):
                temporaryPath.unlink(missing_ok=True)
            return

        self._cacheFileStateTuple = (fileStampTuple, cacheDict)
