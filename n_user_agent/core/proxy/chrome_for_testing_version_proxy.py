from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Any, TypeVar
from urllib.request import Request

from n_log_forge import getLogger

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    CHROME_FOR_TESTING_BUILDS_KEY_STR,
    CHROME_FOR_TESTING_CHANNELS_KEY_STR,
    CHROME_FOR_TESTING_LAST_KNOWN_GOOD_VERSION_URL_STR,
    CHROME_FOR_TESTING_LATEST_PATCH_VERSION_URL_STR,
    CHROME_FOR_TESTING_MAX_REUSE_SECOND_INT,
    CHROME_FOR_TESTING_VERSION_KEY_STR,
    CORE_LOGGER_NAME_STR,
    DEBUGGING_ENV_STR,
    DEFAULT_TIMEOUT_SECOND_INT,
    LOGGER_LEVEL_ENV_STR,
    PACKAGE_USER_AGENT_STR,
)
from n_user_agent.core.helper.happy_eyeballs_connection_helper import openHappyEyeballsUrl
from n_user_agent.core.helper.http_response_helper import (
    getHttpResponseFreshSecond,
    readHttpResponseBody,
)
from n_user_agent.core.helper.logger_config_helper import configureLoggingFromEnv


ValueType = TypeVar("ValueType")
logger = getLogger(
    f"{CORE_LOGGER_NAME_STR}.{__name__.removeprefix('n_user_agent.')}"
)


class ChromeForTestingVersionProxyError(Exception):
    pass


@dataclass(frozen=True)
class _FeedResponse:
    bodyByte: bytes
    requestedAtSecondFloat: float
    freshSecondInt: int
    # What was extracted from each part of the body, so a reused response is parsed once.
    extractedValueByKeyDict: dict[str, Any] = field(default_factory=dict, compare=False)

    def isFresh(self, nowSecondFloat: float) -> bool:
        # The lower bound drops the response when the system clock was set back.
        return 0 <= nowSecondFloat - self.requestedAtSecondFloat < self.freshSecondInt


class ChromeForTestingVersionProxy:
    """Reads the Chrome for Testing feeds.

    Each instance reuses a feed response for as long as its server allows, at most
    ``CHROME_FOR_TESTING_MAX_REUSE_SECOND_INT``, and parses it once. A new instance
    always downloads.
    """

    def __init__(
        self,
        latestPatchVersionUrlStr: str = CHROME_FOR_TESTING_LATEST_PATCH_VERSION_URL_STR,
        lastKnownGoodVersionUrlStr: str = CHROME_FOR_TESTING_LAST_KNOWN_GOOD_VERSION_URL_STR,
        timeoutSecondInt: int = DEFAULT_TIMEOUT_SECOND_INT,
        # Wall clock: a monotonic one can stop while the computer sleeps.
        currentTimeFunc: Callable[[], float] = time.time,
    ) -> None:
        configureLoggingFromEnv(
            CORE_LOGGER_NAME_STR,
            LOGGER_LEVEL_ENV_STR,
            DEBUGGING_ENV_STR,
        )
        self.latestPatchVersionUrlStr = latestPatchVersionUrlStr
        self.lastKnownGoodVersionUrlStr = lastKnownGoodVersionUrlStr
        self.timeoutSecondInt = timeoutSecondInt
        self.currentTimeFunc = currentTimeFunc
        self._feedResponseByUrlDict: dict[str, _FeedResponse] = {}
        logger.debug(
            "Chrome for Testing proxy initialized latestPatchUrl=%s lastKnownGoodUrl=%s timeoutSecond=%s",
            self.latestPatchVersionUrlStr,
            self.lastKnownGoodVersionUrlStr,
            self.timeoutSecondInt,
        )

    def fetchLatestChromeVersionList(self) -> list[str]:
        logger.debug(
            "Chrome for Testing latest patch version fetch requested url=%s",
            self.latestPatchVersionUrlStr,
        )
        versionList = list(
            self._fetchExtractedValue(
                self.latestPatchVersionUrlStr,
                CHROME_FOR_TESTING_BUILDS_KEY_STR,
                self.extractChromeVersionList,
            )
        )
        logger.debug(
            "Chrome for Testing latest patch version fetch parsed rawVersionCount=%s",
            len(versionList),
        )
        return versionList

    def fetchLatestChannelVersionMap(self) -> dict[str, str]:
        logger.debug(
            "Chrome for Testing channel version fetch requested url=%s",
            self.lastKnownGoodVersionUrlStr,
        )
        channelVersionMap = dict(
            self._fetchExtractedValue(
                self.lastKnownGoodVersionUrlStr,
                CHROME_FOR_TESTING_CHANNELS_KEY_STR,
                self.extractChannelVersionMap,
            )
        )
        logger.debug(
            "Chrome for Testing channel version fetch parsed channelVersionMap=%s",
            channelVersionMap,
        )
        return channelVersionMap

    def fetchJsonPayload(self, urlStr: str) -> dict[str, Any]:
        return self._readFeedResponse(urlStr)[1]

    def _readFeedResponse(self, urlStr: str) -> tuple[_FeedResponse, dict[str, Any]]:
        feedResponse = self._getFreshFeedResponse(urlStr)
        if feedResponse is not None:
            logger.debug("Chrome for Testing JSON response reused url=%s", urlStr)
        else:
            feedResponse = self._downloadFeedResponse(urlStr)

        payloadDict = self._parseJsonPayload(urlStr, feedResponse.bodyByte)
        # Stored after parsing, so the next call asks again for an unreadable response.
        self._feedResponseByUrlDict[urlStr] = feedResponse
        return feedResponse, payloadDict

    def _getFreshFeedResponse(self, urlStr: str) -> _FeedResponse | None:
        feedResponse = self._feedResponseByUrlDict.get(urlStr)
        if feedResponse is not None and feedResponse.isFresh(self.currentTimeFunc()):
            return feedResponse

        return None

    def _fetchExtractedValue(
        self,
        urlStr: str,
        payloadKeyStr: str,
        extractFunc: Callable[[dict[str, Any]], ValueType],
    ) -> ValueType:
        """Return what ``extractFunc`` reads from the ``payloadKeyStr`` part of a feed.

        A reused response is parsed once: later calls get the value extracted then,
        which the caller copies before handing it out.
        """
        # A fetchJsonPayload that a subclass or a test replaced reads the feed its own
        # way, so it is asked on every lookup.
        if getattr(self.fetchJsonPayload, "__func__", None) is not _BASE_FETCH_JSON_PAYLOAD_FUNC:
            return extractFunc(self.fetchJsonPayload(urlStr))

        feedResponse = self._getFreshFeedResponse(urlStr)
        if feedResponse is None or payloadKeyStr not in feedResponse.extractedValueByKeyDict:
            feedResponse, payloadDict = self._readFeedResponse(urlStr)
            feedResponse.extractedValueByKeyDict[payloadKeyStr] = extractFunc(payloadDict)
        else:
            logger.debug(
                "Chrome for Testing extracted value reused url=%s payloadKey=%s",
                urlStr,
                payloadKeyStr,
            )

        return feedResponse.extractedValueByKeyDict[payloadKeyStr]

    def _downloadFeedResponse(self, urlStr: str) -> _FeedResponse:
        logger.debug("Chrome for Testing JSON request start url=%s", urlStr)
        requestObject = Request(
            urlStr,
            headers={
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "User-Agent": PACKAGE_USER_AGENT_STR,
            },
        )
        requestedAtSecondFloat = self.currentTimeFunc()

        try:
            with openHappyEyeballsUrl(requestObject, timeout=self.timeoutSecondInt) as responseObject:
                feedResponse = _FeedResponse(
                    bodyByte=readHttpResponseBody(responseObject),
                    requestedAtSecondFloat=requestedAtSecondFloat,
                    freshSecondInt=min(
                        getHttpResponseFreshSecond(responseObject.headers),
                        CHROME_FOR_TESTING_MAX_REUSE_SECOND_INT,
                    ),
                )
        except (OSError, HTTPException) as exc:
            logger.debug(
                "Chrome for Testing JSON request failed url=%s errorType=%s",
                urlStr,
                type(exc).__name__,
            )
            raise ChromeForTestingVersionProxyError(
                f"Unable to fetch Chrome for Testing payload from {urlStr}"
            ) from exc

        logger.debug(
            "Chrome for Testing JSON request success url=%s byteCount=%s freshSecond=%s",
            urlStr,
            len(feedResponse.bodyByte),
            feedResponse.freshSecondInt,
        )
        return feedResponse

    def _parseJsonPayload(self, urlStr: str, payloadByte: bytes) -> dict[str, Any]:
        try:
            payloadObject = json.loads(payloadByte.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            logger.debug(
                "Chrome for Testing JSON parse failed url=%s errorType=%s",
                urlStr,
                type(exc).__name__,
            )
            raise ChromeForTestingVersionProxyError(
                "Chrome for Testing returned invalid JSON."
            ) from exc

        if not isinstance(payloadObject, dict):
            logger.debug(
                "Chrome for Testing JSON payload rejected url=%s payloadType=%s",
                urlStr,
                type(payloadObject).__name__,
            )
            raise ChromeForTestingVersionProxyError(
                "Chrome for Testing payload must be a JSON object."
            )

        logger.debug(
            "Chrome for Testing JSON payload accepted url=%s topLevelKeyList=%s",
            urlStr,
            list(payloadObject.keys()),
        )
        return payloadObject

    def extractChromeVersionList(self, payloadDict: Mapping[str, Any]) -> list[str]:
        buildPayloadObject = payloadDict.get(CHROME_FOR_TESTING_BUILDS_KEY_STR)
        if not isinstance(buildPayloadObject, Mapping):
            raise ChromeForTestingVersionProxyError(
                "Chrome for Testing payload is missing the builds object."
            )

        versionList: list[str] = []
        for buildPayload in buildPayloadObject.values():
            if not isinstance(buildPayload, Mapping):
                continue

            versionObject = buildPayload.get(CHROME_FOR_TESTING_VERSION_KEY_STR)
            if isinstance(versionObject, str):
                versionList.append(versionObject)

        logger.debug(
            "Chrome for Testing build payload extracted versionCount=%s",
            len(versionList),
        )
        return versionList

    def extractChannelVersionMap(self, payloadDict: Mapping[str, Any]) -> dict[str, str]:
        channelPayloadObject = payloadDict.get(CHROME_FOR_TESTING_CHANNELS_KEY_STR)
        if not isinstance(channelPayloadObject, Mapping):
            raise ChromeForTestingVersionProxyError(
                "Chrome for Testing payload is missing the channels object."
            )

        channelVersionMap: dict[str, str] = {}
        for channelStr, channelPayload in channelPayloadObject.items():
            if not isinstance(channelStr, str) or not isinstance(channelPayload, Mapping):
                continue

            versionObject = channelPayload.get(CHROME_FOR_TESTING_VERSION_KEY_STR)
            if isinstance(versionObject, str):
                channelVersionMap[channelStr] = versionObject

        logger.debug(
            "Chrome for Testing channel payload extracted channelCount=%s",
            len(channelVersionMap),
        )
        return channelVersionMap


# The feed reader as this module wrote it. Looked up here once, so that a replacement
# set on the class later is still told apart from it.
_BASE_FETCH_JSON_PAYLOAD_FUNC = ChromeForTestingVersionProxy.fetchJsonPayload
