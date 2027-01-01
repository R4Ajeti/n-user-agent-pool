from __future__ import annotations

import logging
import os
import secrets
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from itertools import islice
from pathlib import Path
from typing import Any, TypeVar, overload

from n_log_forge import getLogger

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    CHANNEL_VERSION_MAP_JSON_KEY_STR,
    CHROME_RELEASE_CHANNEL_LIST,
    CORE_LOGGER_NAME_STR,
    DEBUGGING_ENV_STR,
    DEFAULT_CHROME_RELEASE_CHANNEL_STR,
    KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
    KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
    KEY_VAL_USER_AGENT_LIST_KEY_STR,
    LOGGER_LEVEL_ENV_STR,
    MAX_CHROME_VERSION_COUNT_INT,
    SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT,
    SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST,
    TIMING_DURATION_MILLISECOND_JSON_KEY_STR,
    TIMING_DURATION_SECOND_JSON_KEY_STR,
    TIMING_ERROR_TYPE_JSON_KEY_STR,
    TIMING_FINISHED_AT_UNIX_SECOND_JSON_KEY_STR,
    TIMING_OPERATION_JSON_KEY_STR,
    TIMING_RESULT_JSON_KEY_STR,
    TIMING_SUCCESS_BOOL_JSON_KEY_STR,
    TIMING_TIMING_JSON_KEY_STR,
    USER_AGENT_HISTORY_BACKEND_ENV_STR,
    USER_AGENT_HISTORY_CHROME_VERSION_JSON_KEY_STR,
    USER_AGENT_HISTORY_CREATED_AT_UNIX_SECOND_JSON_KEY_STR,
    USER_AGENT_HISTORY_DEFAULT_BACKEND_STR,
    USER_AGENT_HISTORY_FIREBASE_FIRESTORE_BACKEND_STR,
    USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR,
    USER_AGENT_HISTORY_KEY_VAL_BACKEND_STR,
    USER_AGENT_HISTORY_MEMORY_BACKEND_STR,
    USER_AGENT_HISTORY_PLATFORM_FAMILY_JSON_KEY_STR,
    USER_AGENT_HISTORY_SOURCE_METHOD_JSON_KEY_STR,
    USER_AGENT_HISTORY_USER_AGENT_JSON_KEY_STR,
    USER_AGENT_JSON_KEY_STR,
    USER_AGENT_LIST_JSON_KEY_STR,
    USER_AGENT_POOL_CACHE_BACKEND_ENV_STR,
    USER_AGENT_POOL_CACHE_DEFAULT_BACKEND_STR,
    USER_AGENT_POOL_CACHE_DIRECTORY_NAME_STR,
    USER_AGENT_POOL_CACHE_FILE_ENV_STR,
    USER_AGENT_POOL_CACHE_FILE_NAME_STR,
    USER_AGENT_POOL_CACHE_MEMORY_BACKEND_STR,
)
from n_user_agent.core.helper.balanced_random_choice_helper import (
    chooseLeastUsed,
    iterateShuffledByGroup,
)
from n_user_agent.core.helper.dotted_version_format_helper import (
    isValidDottedVersion,
    sortDottedVersionList,
)
from n_user_agent.core.helper.logger_config_helper import configureLoggingFromEnv
from n_user_agent.core.helper.user_cache_directory_helper import getUserCacheDirectoryPath
from n_user_agent.core.helper.user_agent_format_helper import (
    buildChromeUserAgent,
    extractChromeVersionFromUserAgent,
    getDesktopPlatformFamily,
    isValidChromeUserAgent,
    parseChromeUserAgent,
)
from n_user_agent.core.proxy.chrome_for_testing_version_proxy import (
    ChromeForTestingVersionProxy,
    ChromeForTestingVersionProxyError,
)
from n_user_agent.core.proxy.firebase_firestore_history_proxy import (
    FirebaseFirestoreHistoryProxy,
    FirebaseFirestoreHistoryProxyError,
)
from n_user_agent.core.proxy.firebase_realtime_database_history_proxy import (
    FirebaseRealtimeDatabaseHistoryProxy,
    FirebaseRealtimeDatabaseHistoryProxyError,
)
from n_user_agent.core.proxy.key_val_store_proxy import KeyValStoreProxy, KeyValStoreProxyError
from n_user_agent.core.repo.chrome_user_agent_pool_repo import ChromeUserAgentPoolRepo
from n_user_agent.core.repo.user_agent_history_repo import UserAgentHistoryRepo
from n_user_agent.core.service.chrome_user_agent_pool_error import (
    ChromeUserAgentPoolUnavailableError,
    ChromeVersionPayloadError,
)


ResultType = TypeVar("ResultType")
logger = getLogger(
    f"{CORE_LOGGER_NAME_STR}.{__name__.removeprefix('n_user_agent.')}"
)


class ChromeUserAgentPoolService:
    def __init__(
        self,
        chromeForTestingVersionProxy: ChromeForTestingVersionProxy | None = None,
        keyValStoreProxy: KeyValStoreProxy | None = None,
        firebaseRealtimeDatabaseHistoryProxy: FirebaseRealtimeDatabaseHistoryProxy | None = None,
        firebaseFirestoreHistoryProxy: FirebaseFirestoreHistoryProxy | None = None,
        chromeUserAgentPoolRepo: ChromeUserAgentPoolRepo | None = None,
        userAgentHistoryRepo: UserAgentHistoryRepo | None = None,
        randomGenerator: Any | None = None,
    ) -> None:
        configureLoggingFromEnv(
            CORE_LOGGER_NAME_STR,
            LOGGER_LEVEL_ENV_STR,
            DEBUGGING_ENV_STR,
        )
        self.chromeForTestingVersionProxy = (
            chromeForTestingVersionProxy or ChromeForTestingVersionProxy()
        )
        self.keyValStoreProxy = keyValStoreProxy or KeyValStoreProxy()
        self.firebaseRealtimeDatabaseHistoryProxy = (
            firebaseRealtimeDatabaseHistoryProxy
            or FirebaseRealtimeDatabaseHistoryProxy()
        )
        self.firebaseFirestoreHistoryProxy = (
            firebaseFirestoreHistoryProxy or FirebaseFirestoreHistoryProxy()
        )
        self.chromeUserAgentPoolRepo = chromeUserAgentPoolRepo or ChromeUserAgentPoolRepo(
            cacheFilePath=self.resolveChromeUserAgentPoolCacheFilePath()
        )
        self.userAgentHistoryRepo = userAgentHistoryRepo or UserAgentHistoryRepo()
        self.randomGenerator = randomGenerator or secrets.SystemRandom()
        self._savedKeyValJsonDict: dict[str, Any] = {}
        # The last input and result of each step that an unchanged feed repeats: the
        # sorted versions, the pool of the newest builds, and the checked pool.
        self._sortedVersionTuple: tuple[list[str] | None, list[str]] = (None, [])
        self._newestPoolTuple: tuple[list[str] | None, list[str]] = (None, [])
        self._checkedPoolTuple: tuple[list[str] | None, list[str]] = (None, [])
        logger.debug(
            "Chrome user-agent pool service initialized randomGenerator=%s historyBackend=%s cacheFile=%s",
            type(self.randomGenerator).__name__,
            self.resolveUserAgentHistoryBackend(),
            getattr(self.chromeUserAgentPoolRepo, "cacheFilePath", None),
        )

    def latest(self, count: int | None = None) -> str | list[str]:
        return self.runTimedOperation("latest", lambda: self._latest(count))

    def _latest(self, count: int | None = None) -> str | list[str]:
        logger.debug("Latest user-agent requested count=%s", count)
        self.validateCount(count)
        userAgentList = self.getFreshOrCachedUserAgents()
        resultObject = self.sliceUserAgentResult(userAgentList, count)
        logger.debug(
            "Latest user-agent resolved count=%s poolSize=%s resultType=%s",
            count,
            len(userAgentList),
            type(resultObject).__name__,
        )
        return resultObject

    @overload
    def random(
        self,
        channelStr: str | None = None,
        count: int | None = None,
        platformFamilyList: str | Sequence[str] | None = None,
        releaseChannelList: str | Sequence[str] | None = None,
        *,
        resultCount: None = None,
    ) -> str: ...

    @overload
    def random(
        self,
        channelStr: str | None = None,
        count: int | None = None,
        platformFamilyList: str | Sequence[str] | None = None,
        releaseChannelList: str | Sequence[str] | None = None,
        *,
        resultCount: int,
    ) -> list[str]: ...

    def random(
        self,
        channelStr: str | None = None,
        count: int | None = None,
        platformFamilyList: str | Sequence[str] | None = None,
        releaseChannelList: str | Sequence[str] | None = None,
        *,
        resultCount: int | None = None,
    ) -> str | list[str]:
        """Return one random user agent, or a list when ``resultCount`` is given.

        One value comes from the newest Chrome builds. A list comes from a single
        lookup of every build in the feed and holds up to ``resultCount`` different
        user agents that vary as much as possible, in the order to use them.
        ``count`` is separate: it limits the candidates to the newest ones before the
        random choice.
        """
        return self.runTimedOperation(
            "random",
            lambda: self._random(
                channelStr,
                count,
                platformFamilyList,
                releaseChannelList,
                resultCount,
            ),
        )

    def _random(
        self,
        channelStr: str | None = None,
        count: int | None = None,
        platformFamilyList: str | Sequence[str] | None = None,
        releaseChannelList: str | Sequence[str] | None = None,
        resultCount: int | None = None,
    ) -> str | list[str]:
        if resultCount is not None and not isinstance(resultCount, int):
            raise ValueError("resultCount must be an integer.")

        cleanReleaseChannelList = self.resolveRandomReleaseChannelList(
            channelStr,
            releaseChannelList,
        )
        logger.debug(
            "Random user-agent requested channel=%s releaseChannelList=%s count=%s platformFamilyList=%s resultCount=%s",
            channelStr,
            cleanReleaseChannelList,
            count,
            platformFamilyList,
            resultCount,
        )
        if resultCount is not None and resultCount <= 0:
            return []

        userAgentList = self.getRandomCandidateUserAgentList(
            releaseChannelList=cleanReleaseChannelList or None,
            count=count,
            platformFamilyList=platformFamilyList,
            resultCount=resultCount,
        )

        if not userAgentList:
            raise ChromeUserAgentPoolUnavailableError(
                "No valid Chrome user-agent strings are available."
            )

        previousUserAgentStr = self.getLastRandomUserAgent()
        if resultCount is None:
            selectedUserAgentList = [
                self.chooseNextRandomUserAgent(userAgentList, previousUserAgentStr)
            ]
        else:
            selectedUserAgentList = self.chooseRandomUserAgentList(
                userAgentList,
                resultCount,
                previousUserAgentStr,
            )
        # The next call must differ from the value the caller uses last.
        self.saveLastRandomUserAgent(selectedUserAgentList[-1])
        # Asked once: a batch can hold thousands of values.
        debugBool = logger.isEnabledFor(logging.DEBUG)
        for selectedUserAgentStr in selectedUserAgentList:
            self.appendUserAgentHistory(selectedUserAgentStr, "random")
            if debugBool:
                logger.debug(
                    "Random user-agent selected chromeVersion=%s platformFamily=%s",
                    extractChromeVersionFromUserAgent(selectedUserAgentStr),
                    getDesktopPlatformFamily(selectedUserAgentStr),
                )

        return selectedUserAgentList[0] if resultCount is None else selectedUserAgentList

    def latestWithTiming(self, count: int | None = None) -> dict[str, Any]:
        resultObject = self.latest(count)
        return self.buildResultWithTiming(resultObject)

    def randomWithTiming(
        self,
        channelStr: str | None = None,
        count: int | None = None,
        platformFamilyList: str | Sequence[str] | None = None,
        releaseChannelList: str | Sequence[str] | None = None,
        *,
        resultCount: int | None = None,
    ) -> dict[str, Any]:
        resultObject = self.random(
            channelStr=channelStr,
            count=count,
            platformFamilyList=platformFamilyList,
            releaseChannelList=releaseChannelList,
            resultCount=resultCount,
        )
        return self.buildResultWithTiming(resultObject)

    def latestByChannel(
        self,
        channelStr: str = DEFAULT_CHROME_RELEASE_CHANNEL_STR,
        count: int | None = None,
    ) -> str | list[str]:
        return self.runTimedOperation(
            "latestByChannel",
            lambda: self._latestByChannel(channelStr, count),
        )

    def _latestByChannel(
        self,
        channelStr: str = DEFAULT_CHROME_RELEASE_CHANNEL_STR,
        count: int | None = None,
    ) -> str | list[str]:
        logger.debug("Latest user-agent by channel requested channel=%s count=%s", channelStr, count)
        self.validateCount(count)
        userAgentList = self.getLatestByChannelUserAgentList(channelStr)
        resultObject = self.sliceUserAgentResult(userAgentList, count)
        logger.debug(
            "Latest user-agent by channel resolved channel=%s poolSize=%s resultType=%s",
            channelStr,
            len(userAgentList),
            type(resultObject).__name__,
        )
        return resultObject

    def latestByChannelWithTiming(
        self,
        channelStr: str = DEFAULT_CHROME_RELEASE_CHANNEL_STR,
        count: int | None = None,
    ) -> dict[str, Any]:
        resultObject = self.latestByChannel(channelStr, count)
        return self.buildResultWithTiming(resultObject)

    def latestVersion(self, channelStr: str | None = None) -> str:
        return self.runTimedOperation(
            "latestVersion",
            lambda: self._latestVersion(channelStr),
        )

    def _latestVersion(self, channelStr: str | None = None) -> str:
        logger.debug("Latest Chrome version requested channel=%s", channelStr)
        if channelStr is not None:
            cleanChannelStr = self.normalizeChannel(channelStr)
            channelVersionMap = self._channelVersionMap()
            versionStr = channelVersionMap.get(cleanChannelStr)
            if not versionStr:
                raise ChromeUserAgentPoolUnavailableError(
                    f"No Chrome version is available for channel {cleanChannelStr}."
                )
            logger.debug(
                "Latest Chrome version resolved channel=%s version=%s",
                cleanChannelStr,
                versionStr,
            )
            return versionStr

        try:
            versionList = self.fetchLatestChromeVersions()
            if versionList:
                logger.debug("Latest Chrome version resolved version=%s", versionList[0])
                return versionList[0]
        except (ChromeForTestingVersionProxyError, ChromeVersionPayloadError):
            logger.debug("Latest Chrome version remote fetch failed, trying cached user agents")
            cachedUserAgentList = self.getCachedUserAgents()
            for userAgentStr in cachedUserAgentList:
                versionStr = extractChromeVersionFromUserAgent(userAgentStr)
                if versionStr is not None:
                    logger.debug("Latest Chrome version resolved from cache version=%s", versionStr)
                    return versionStr

        logger.debug("Latest Chrome version unavailable after remote and cache attempts")
        raise ChromeUserAgentPoolUnavailableError("No valid Chrome versions are available.")

    def channelVersionMap(self) -> dict[str, str]:
        return self.runTimedOperation("channelVersionMap", self._channelVersionMap)

    def _channelVersionMap(self) -> dict[str, str]:
        logger.debug("Chrome channel version map requested")
        try:
            channelVersionMap = self.fetchLatestChannelVersionMap()
            self.saveChannelVersionMap(channelVersionMap)
            logger.debug(
                "Chrome channel version map resolved from remote channelVersionMap=%s",
                channelVersionMap,
            )
            return channelVersionMap
        except (ChromeForTestingVersionProxyError, ChromeVersionPayloadError):
            logger.debug("Chrome channel version map remote fetch failed, trying cache")
            cachedChannelVersionMap = self.getCachedChannelVersionMap()
            if cachedChannelVersionMap:
                logger.debug(
                    "Chrome channel version map resolved from cache channelVersionMap=%s",
                    cachedChannelVersionMap,
                )
                return cachedChannelVersionMap
            logger.debug("Chrome channel version map unavailable after remote and cache attempts")
            raise ChromeUserAgentPoolUnavailableError(
                "Chrome channel versions are unavailable and no cached values exist."
            )

    def supportedPlatformList(self) -> dict[str, list[str]]:
        logger.debug("Supported platform list requested")
        return {
            familyStr: list(platformFragmentList)
            for familyStr, platformFragmentList
            in SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT.items()
        }

    def lastTiming(self) -> dict[str, object] | None:
        return self.chromeUserAgentPoolRepo.getLastCallTiming()

    def timingHistory(self) -> list[dict[str, object]]:
        return self.chromeUserAgentPoolRepo.getCallTimingList()

    def history(self, count: int | None = None) -> list[dict[str, object]]:
        return self.runTimedOperation("history", lambda: self._history(count))

    def _history(self, count: int | None = None) -> list[dict[str, object]]:
        self.validateCount(count)
        return self.userAgentHistoryRepo.getHistoryRecordList(count)

    def fetchLatestChromeVersions(
        self,
        versionCount: int | None = MAX_CHROME_VERSION_COUNT_INT,
    ) -> list[str]:
        """Return the newest Chrome versions, or every version in the feed for ``None``."""
        logger.debug("Fetching latest Chrome versions from Chrome for Testing proxy")
        # A copy, so a proxy that changes its own list later cannot look unchanged.
        versionList = list(self.chromeForTestingVersionProxy.fetchLatestChromeVersionList())
        previousVersionList, cleanVersionList = self._sortedVersionTuple
        if versionList != previousVersionList:
            cleanVersionList = sortDottedVersionList(versionList)
            self._sortedVersionTuple = (versionList, cleanVersionList)
        if not cleanVersionList:
            logger.debug(
                "Latest Chrome version payload invalid rawVersionCount=%s validVersionCount=0",
                len(versionList),
            )
            raise ChromeVersionPayloadError("Chrome for Testing returned no valid versions.")

        limitedVersionList = cleanVersionList[:versionCount]
        logger.debug(
            "Latest Chrome versions fetched rawVersionCount=%s validVersionCount=%s keptVersionCount=%s newestVersion=%s",
            len(versionList),
            len(cleanVersionList),
            len(limitedVersionList),
            limitedVersionList[0],
        )
        return limitedVersionList

    def fetchLatestChannelVersionMap(self) -> dict[str, str]:
        logger.debug("Fetching latest Chrome channel versions from Chrome for Testing proxy")
        rawChannelVersionMap = self.chromeForTestingVersionProxy.fetchLatestChannelVersionMap()
        cleanChannelVersionMap: dict[str, str] = {}

        for channelStr in CHROME_RELEASE_CHANNEL_LIST:
            versionStr = rawChannelVersionMap.get(channelStr)
            if isValidDottedVersion(versionStr):
                cleanChannelVersionMap[channelStr] = versionStr

        if not cleanChannelVersionMap:
            logger.debug(
                "Chrome channel version payload invalid rawChannelCount=%s validChannelCount=0",
                len(rawChannelVersionMap),
            )
            raise ChromeVersionPayloadError("Chrome for Testing returned no valid channels.")

        logger.debug(
            "Chrome channel versions fetched rawChannelCount=%s validChannelCount=%s channelVersionMap=%s",
            len(rawChannelVersionMap),
            len(cleanChannelVersionMap),
            cleanChannelVersionMap,
        )
        return cleanChannelVersionMap

    def generateUserAgents(
        self,
        chromeVersionList: Sequence[str],
        platformFragmentList: Sequence[str] | None = None,
    ) -> list[str]:
        cleanVersionList = sortDottedVersionList(chromeVersionList)
        selectedPlatformFragmentList = (
            list(platformFragmentList)
            if platformFragmentList is not None
            else SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST
        )

        userAgentList: list[str] = []
        seenUserAgentSet: set[str] = set()
        skippedUserAgentCountInt = 0

        for chromeVersionStr in cleanVersionList:
            for platformFragmentStr in selectedPlatformFragmentList:
                try:
                    userAgentStr = buildChromeUserAgent(
                        chromeVersionStr,
                        platformFragmentStr,
                    )
                except ValueError:
                    skippedUserAgentCountInt += 1
                    continue

                if userAgentStr in seenUserAgentSet:
                    continue

                if not isValidChromeUserAgent(userAgentStr):
                    skippedUserAgentCountInt += 1
                    continue

                seenUserAgentSet.add(userAgentStr)
                userAgentList.append(userAgentStr)

        logger.debug(
            "Chrome user-agent pool generated inputVersionCount=%s validVersionCount=%s platformCount=%s generatedUserAgentCount=%s skippedUserAgentCount=%s",
            len(chromeVersionList),
            len(cleanVersionList),
            len(selectedPlatformFragmentList),
            len(userAgentList),
            skippedUserAgentCountInt,
        )
        return userAgentList

    def getFreshOrCachedUserAgents(self) -> list[str]:
        return self.getFreshOrCachedPool()[0]

    def getFreshOrCachedPool(self) -> tuple[list[str], list[str]]:
        """Return the user agents of the newest builds, and every Chrome version in the feed.

        Without the feed, the user agents are the cached ones and there are no versions.
        """
        logger.debug("Resolving fresh or cached Chrome user-agent pool")
        try:
            chromeVersionList = self.fetchLatestChromeVersions(None)
            newestVersionList = chromeVersionList[:MAX_CHROME_VERSION_COUNT_INT]
            previousVersionList, newestUserAgentList = self._newestPoolTuple
            if newestVersionList != previousVersionList:
                newestUserAgentList = self.generateUserAgents(newestVersionList)
                self._newestPoolTuple = (newestVersionList, newestUserAgentList)
            if not newestUserAgentList:
                raise ChromeVersionPayloadError("No valid Chrome user agents were generated.")
            # A copy, so a caller that changes its list leaves the kept one alone.
            userAgentList = list(newestUserAgentList)
            self.saveUserAgents(userAgentList)
            logger.debug(
                "Chrome user-agent pool resolved from remote generatedUserAgentCount=%s",
                len(userAgentList),
            )
            return userAgentList, chromeVersionList
        except (ChromeForTestingVersionProxyError, ChromeVersionPayloadError):
            logger.debug("Remote Chrome user-agent pool resolution failed, trying cache")
            cachedUserAgentList = self.getCachedUserAgents()
            if cachedUserAgentList:
                logger.debug(
                    "Chrome user-agent pool resolved from cache cachedUserAgentCount=%s",
                    len(cachedUserAgentList),
                )
                return cachedUserAgentList, []

            logger.debug("Chrome user-agent pool unavailable after remote and cache attempts")
            raise ChromeUserAgentPoolUnavailableError(
                "Chrome versions are unavailable and no cached user-agent pool exists."
            )

    def getRandomCandidateUserAgentList(
        self,
        releaseChannelList: str | Sequence[str] | None = None,
        count: int | None = None,
        platformFamilyList: str | Sequence[str] | None = None,
        resultCount: int | None = None,
    ) -> list[str]:
        """Return the user agents to choose from, newest first.

        Without a channel, one value is chosen from the newest builds, while a batch of
        ``resultCount`` values may use every build in the feed.
        """
        self.validateCount(count)
        cleanReleaseChannelList = self.normalizeReleaseChannelList(releaseChannelList)
        cleanPlatformFamilyList = self.normalizePlatformFamilyList(platformFamilyList)

        if cleanReleaseChannelList:
            platformFragmentList = self.getPlatformFragmentListByFamilyList(
                cleanPlatformFamilyList,
            )
            channelVersionMap = self._channelVersionMap()
            missingChannelList = [
                channelStr
                for channelStr in cleanReleaseChannelList
                if channelStr not in channelVersionMap
            ]
            if missingChannelList:
                raise ChromeUserAgentPoolUnavailableError(
                    "No Chrome version is available for channel(s): "
                    f"{', '.join(missingChannelList)}."
                )

            userAgentList = self.generateUserAgents(
                [channelVersionMap[channelStr] for channelStr in cleanReleaseChannelList],
                platformFragmentList,
            )
            sourceStr = "channel"
        else:
            userAgentList, chromeVersionList = self.getFreshOrCachedPool()
            if resultCount is not None and chromeVersionList:
                userAgentList = self.generateUserAgents(
                    self.chooseBatchVersionList(chromeVersionList, resultCount, count)
                )
            if cleanPlatformFamilyList:
                userAgentList = self.filterUserAgentListByPlatformFamily(
                    userAgentList,
                    cleanPlatformFamilyList,
                )
            sourceStr = "freshOrCached"

        if count is not None:
            slicedUserAgentObject = self.sliceUserAgentResult(userAgentList, count)
            if isinstance(slicedUserAgentObject, str):
                userAgentList = [slicedUserAgentObject]
            else:
                userAgentList = slicedUserAgentObject

        if not userAgentList:
            raise ChromeUserAgentPoolUnavailableError(
                "No valid Chrome user-agent strings match the requested random options."
            )

        logger.debug(
            "Random candidate user-agent pool resolved source=%s releaseChannelList=%s count=%s platformFamilyList=%s candidatePoolSize=%s",
            sourceStr,
            cleanReleaseChannelList,
            count,
            cleanPlatformFamilyList,
            len(userAgentList),
        )
        return userAgentList

    def chooseBatchVersionList(
        self,
        chromeVersionList: list[str],
        resultCount: int,
        count: int | None = None,
    ) -> list[str]:
        """Return the builds a batch can need: the newest for ``count``, else a random spread.

        Every build has at least one user agent for any platform choice, so a batch
        never needs more builds than values.
        """
        if count is not None:
            return chromeVersionList[:count]

        return list(
            islice(
                self.iterateRandomVersion(chromeVersionList),
                min(resultCount, len(chromeVersionList)),
            )
        )

    def iterateRandomVersion(self, chromeVersionList: Iterable[str]) -> Iterator[str]:
        """Yield every Chrome version once in random order, the major versions taking turns."""
        return iterateShuffledByGroup(
            chromeVersionList,
            lambda versionStr: versionStr.partition(".")[0],
            self.randomGenerator,
        )

    def getLatestByChannelUserAgentList(self, channelStr: str) -> list[str]:
        cleanChannelStr = self.normalizeChannel(channelStr)
        channelVersionMap = self._channelVersionMap()
        versionStr = channelVersionMap.get(cleanChannelStr)
        if not versionStr:
            raise ChromeUserAgentPoolUnavailableError(
                f"No Chrome version is available for channel {cleanChannelStr}."
            )

        userAgentList = self.generateUserAgents([versionStr])
        if not userAgentList:
            raise ChromeUserAgentPoolUnavailableError(
                f"No valid user agents were generated for channel {cleanChannelStr}."
            )
        logger.debug(
            "Chrome user-agent pool generated for channel channel=%s version=%s generatedUserAgentCount=%s",
            cleanChannelStr,
            versionStr,
            len(userAgentList),
        )
        return userAgentList

    def getCachedUserAgents(self) -> list[str]:
        logger.debug("Reading cached Chrome user-agent pool")
        keyValUserAgentList = self.readUserAgentListFromKeyVal()
        if keyValUserAgentList:
            self.chromeUserAgentPoolRepo.saveUserAgentList(keyValUserAgentList)
            logger.debug(
                "Cached Chrome user-agent pool loaded from Keyval userAgentCount=%s",
                len(keyValUserAgentList),
            )
            return keyValUserAgentList

        repoUserAgentList = self.chromeUserAgentPoolRepo.getUserAgentList()
        cleanRepoUserAgentList = [
            userAgentStr
            for userAgentStr in repoUserAgentList
            if isValidChromeUserAgent(userAgentStr)
        ]
        logger.debug(
            "Cached Chrome user-agent pool loaded from repo userAgentCount=%s",
            len(cleanRepoUserAgentList),
        )
        return cleanRepoUserAgentList

    def saveUserAgents(self, userAgentList: list[str]) -> None:
        previousUserAgentList, cleanUserAgentList = self._checkedPoolTuple
        if userAgentList != previousUserAgentList:
            cleanUserAgentList = [
                userAgentStr
                for userAgentStr in userAgentList
                if isValidChromeUserAgent(userAgentStr)
            ]
            self._checkedPoolTuple = (list(userAgentList), cleanUserAgentList)
        self.chromeUserAgentPoolRepo.saveUserAgentList(cleanUserAgentList)
        logger.debug(
            "Chrome user-agent pool saved to repo key=%s userAgentCount=%s",
            KEY_VAL_USER_AGENT_LIST_KEY_STR,
            len(cleanUserAgentList),
        )

        keyValSavedBool = self.saveChangedKeyValJson(
            KEY_VAL_USER_AGENT_LIST_KEY_STR,
            {USER_AGENT_LIST_JSON_KEY_STR: cleanUserAgentList},
        )
        logger.debug(
            "Chrome user-agent pool Keyval save attempted key=%s saved=%s userAgentCount=%s",
            KEY_VAL_USER_AGENT_LIST_KEY_STR,
            keyValSavedBool,
            len(cleanUserAgentList),
        )

    def getLastRandomUserAgent(self) -> str | None:
        logger.debug("Reading last random Chrome user-agent")
        keyValLastRandomUserAgentStr = self.readLastRandomUserAgentFromKeyVal()
        if keyValLastRandomUserAgentStr:
            self.chromeUserAgentPoolRepo.saveLastRandomUserAgent(
                keyValLastRandomUserAgentStr
            )
            logger.debug("Last random Chrome user-agent loaded from Keyval")
            return keyValLastRandomUserAgentStr

        repoLastRandomUserAgentStr = self.chromeUserAgentPoolRepo.getLastRandomUserAgent()
        logger.debug(
            "Last random Chrome user-agent loaded from repo found=%s",
            repoLastRandomUserAgentStr is not None,
        )
        return repoLastRandomUserAgentStr

    def saveLastRandomUserAgent(self, userAgentStr: str) -> None:
        if not isValidChromeUserAgent(userAgentStr):
            raise ValueError("Cannot save an invalid Chrome user-agent string.")

        self.chromeUserAgentPoolRepo.saveLastRandomUserAgent(userAgentStr)
        logger.debug(
            "Last random Chrome user-agent saved to repo chromeVersion=%s platformFamily=%s",
            extractChromeVersionFromUserAgent(userAgentStr),
            getDesktopPlatformFamily(userAgentStr),
        )
        keyValSavedBool = self.safeSetKeyValValue(
            KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
            userAgentStr,
        )
        logger.info(
            "Last random Chrome user-agent Keyval location saved=%s getUrl=%s chunkGetUrlList=%s chromeVersion=%s platformFamily=%s",
            keyValSavedBool,
            self.getKeyValGetUrlForLog(KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR),
            self.getKeyValChunkGetUrlListForLog(
                KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
                userAgentStr,
            ),
            extractChromeVersionFromUserAgent(userAgentStr),
            getDesktopPlatformFamily(userAgentStr),
        )
        logger.debug(
            "Last random Chrome user-agent Keyval save attempted key=%s saved=%s chromeVersion=%s platformFamily=%s",
            KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
            keyValSavedBool,
            extractChromeVersionFromUserAgent(userAgentStr),
            getDesktopPlatformFamily(userAgentStr),
        )

    def appendUserAgentHistory(self, userAgentStr: str, sourceMethodStr: str) -> bool:
        if not isValidChromeUserAgent(userAgentStr):
            logger.debug("User-agent history append skipped reason=invalid_user_agent")
            return False

        historyRecordDict = self.buildUserAgentHistoryRecord(
            userAgentStr,
            sourceMethodStr,
        )
        self.userAgentHistoryRepo.appendHistoryRecord(historyRecordDict)
        backendStr = self.resolveUserAgentHistoryBackend()

        if backendStr in (
            USER_AGENT_HISTORY_MEMORY_BACKEND_STR,
            USER_AGENT_HISTORY_KEY_VAL_BACKEND_STR,
        ):
            logger.debug(
                "User-agent history saved to repo backend=%s chromeVersion=%s platformFamily=%s",
                backendStr,
                historyRecordDict[USER_AGENT_HISTORY_CHROME_VERSION_JSON_KEY_STR],
                historyRecordDict[USER_AGENT_HISTORY_PLATFORM_FAMILY_JSON_KEY_STR],
            )
            return True

        if backendStr == USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR:
            return self.safeAppendFirebaseRealtimeDatabaseHistory(historyRecordDict)

        if backendStr == USER_AGENT_HISTORY_FIREBASE_FIRESTORE_BACKEND_STR:
            return self.safeAppendFirebaseFirestoreHistory(historyRecordDict)

        logger.debug(
            "User-agent history saved to repo only reason=unsupported_backend backend=%s",
            backendStr,
        )
        return False

    def buildUserAgentHistoryRecord(
        self,
        userAgentStr: str,
        sourceMethodStr: str,
    ) -> dict[str, object]:
        chromeVersionStr = extractChromeVersionFromUserAgent(userAgentStr)
        if chromeVersionStr is None:
            raise ValueError("Cannot build history record for invalid Chrome user-agent.")

        return {
            USER_AGENT_HISTORY_USER_AGENT_JSON_KEY_STR: userAgentStr,
            USER_AGENT_HISTORY_CHROME_VERSION_JSON_KEY_STR: chromeVersionStr,
            USER_AGENT_HISTORY_PLATFORM_FAMILY_JSON_KEY_STR: getDesktopPlatformFamily(userAgentStr),
            USER_AGENT_HISTORY_SOURCE_METHOD_JSON_KEY_STR: sourceMethodStr,
            USER_AGENT_HISTORY_CREATED_AT_UNIX_SECOND_JSON_KEY_STR: int(time.time()),
        }

    def resolveUserAgentHistoryBackend(self) -> str:
        backendStr = os.getenv(
            USER_AGENT_HISTORY_BACKEND_ENV_STR,
            USER_AGENT_HISTORY_DEFAULT_BACKEND_STR,
        )
        if not isinstance(backendStr, str) or not backendStr.strip():
            return USER_AGENT_HISTORY_DEFAULT_BACKEND_STR

        return backendStr.strip().lower()

    def resolveChromeUserAgentPoolCacheFilePath(self) -> Path | None:
        """The file that keeps the pool between processes, or None to keep it in memory."""
        backendStr = (os.getenv(USER_AGENT_POOL_CACHE_BACKEND_ENV_STR) or "").strip().lower()
        if (backendStr or USER_AGENT_POOL_CACHE_DEFAULT_BACKEND_STR) == USER_AGENT_POOL_CACHE_MEMORY_BACKEND_STR:
            return None

        cacheFileStr = (os.getenv(USER_AGENT_POOL_CACHE_FILE_ENV_STR) or "").strip()
        if cacheFileStr:
            return Path(cacheFileStr).expanduser()

        try:
            cacheDirectoryPath = getUserCacheDirectoryPath(USER_AGENT_POOL_CACHE_DIRECTORY_NAME_STR)
        except RuntimeError:
            logger.debug("Chrome user-agent pool cache kept in memory reason=no_home_directory")
            return None

        return cacheDirectoryPath / USER_AGENT_POOL_CACHE_FILE_NAME_STR

    def safeAppendFirebaseRealtimeDatabaseHistory(
        self,
        historyRecordDict: dict[str, object],
    ) -> bool:
        try:
            appendedBool = bool(
                self.firebaseRealtimeDatabaseHistoryProxy.appendHistoryRecord(
                    historyRecordDict,
                )
            )
            logger.debug(
                "Firebase Realtime Database history append completed appended=%s",
                appendedBool,
            )
            return appendedBool
        except (FirebaseRealtimeDatabaseHistoryProxyError, AttributeError, ValueError):
            logger.debug("Firebase Realtime Database history append failed safely")
            return False

    def safeAppendFirebaseFirestoreHistory(
        self,
        historyRecordDict: dict[str, object],
    ) -> bool:
        try:
            appendedBool = bool(
                self.firebaseFirestoreHistoryProxy.appendHistoryRecord(
                    historyRecordDict,
                )
            )
            logger.debug(
                "Firebase Firestore history append completed appended=%s",
                appendedBool,
            )
            return appendedBool
        except (FirebaseFirestoreHistoryProxyError, AttributeError, ValueError):
            logger.debug("Firebase Firestore history append failed safely")
            return False

    def getCachedChannelVersionMap(self) -> dict[str, str]:
        logger.debug("Reading cached Chrome channel version map")
        keyValChannelVersionMap = self.readChannelVersionMapFromKeyVal()
        if keyValChannelVersionMap:
            self.chromeUserAgentPoolRepo.saveChannelVersionMap(keyValChannelVersionMap)
            logger.debug(
                "Chrome channel version map loaded from Keyval channelVersionMap=%s",
                keyValChannelVersionMap,
            )
            return keyValChannelVersionMap

        repoChannelVersionMap = self.chromeUserAgentPoolRepo.getChannelVersionMap()
        cleanRepoChannelVersionMap = {
            channelStr: versionStr
            for channelStr, versionStr in repoChannelVersionMap.items()
            if channelStr in CHROME_RELEASE_CHANNEL_LIST and isValidDottedVersion(versionStr)
        }
        logger.debug(
            "Chrome channel version map loaded from repo channelVersionMap=%s",
            cleanRepoChannelVersionMap,
        )
        return cleanRepoChannelVersionMap

    def saveChannelVersionMap(self, channelVersionMap: dict[str, str]) -> None:
        cleanChannelVersionMap = {
            channelStr: versionStr
            for channelStr, versionStr in channelVersionMap.items()
            if channelStr in CHROME_RELEASE_CHANNEL_LIST and isValidDottedVersion(versionStr)
        }
        self.chromeUserAgentPoolRepo.saveChannelVersionMap(cleanChannelVersionMap)
        logger.debug(
            "Chrome channel version map saved to repo key=%s channelVersionMap=%s",
            KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
            cleanChannelVersionMap,
        )

        keyValSavedBool = self.saveChangedKeyValJson(
            KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
            {CHANNEL_VERSION_MAP_JSON_KEY_STR: cleanChannelVersionMap},
        )
        logger.debug(
            "Chrome channel version map Keyval save attempted key=%s saved=%s channelCount=%s",
            KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
            keyValSavedBool,
            len(cleanChannelVersionMap),
        )

    def readUserAgentListFromKeyVal(self) -> list[str]:
        logger.debug("Reading user-agent list from Keyval key=%s", KEY_VAL_USER_AGENT_LIST_KEY_STR)
        valueObject = self.safeGetKeyValJson(KEY_VAL_USER_AGENT_LIST_KEY_STR)
        if isinstance(valueObject, dict):
            candidateObject = valueObject.get(USER_AGENT_LIST_JSON_KEY_STR)
        else:
            candidateObject = valueObject

        if not isinstance(candidateObject, list):
            logger.debug(
                "Keyval user-agent list missing or invalid key=%s valueType=%s",
                KEY_VAL_USER_AGENT_LIST_KEY_STR,
                type(candidateObject).__name__,
            )
            return []

        cleanUserAgentList = [
            userAgentStr
            for userAgentStr in candidateObject
            if isValidChromeUserAgent(userAgentStr)
        ]
        logger.debug(
            "Keyval user-agent list read key=%s rawCount=%s validCount=%s",
            KEY_VAL_USER_AGENT_LIST_KEY_STR,
            len(candidateObject),
            len(cleanUserAgentList),
        )
        return cleanUserAgentList

    def readLastRandomUserAgentFromKeyVal(self) -> str | None:
        logger.debug(
            "Reading last random user-agent from Keyval key=%s",
            KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
        )
        rawValueObject = self.safeGetKeyValValue(KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR)
        if rawValueObject is None:
            return None

        if isValidChromeUserAgent(rawValueObject):
            logger.debug(
                "Keyval last random user-agent raw value read key=%s chromeVersion=%s platformFamily=%s",
                KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
                extractChromeVersionFromUserAgent(rawValueObject),
                getDesktopPlatformFamily(rawValueObject),
            )
            return rawValueObject

        valueObject = self.safeGetKeyValJson(KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR)
        if isinstance(valueObject, dict):
            candidateObject = valueObject.get(USER_AGENT_JSON_KEY_STR)
        else:
            candidateObject = valueObject

        if isValidChromeUserAgent(candidateObject):
            logger.debug(
                "Keyval last random user-agent read key=%s chromeVersion=%s platformFamily=%s",
                KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
                extractChromeVersionFromUserAgent(candidateObject),
                getDesktopPlatformFamily(candidateObject),
            )
            return candidateObject

        logger.debug(
            "Keyval last random user-agent missing or invalid key=%s valueType=%s",
            KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
            type(candidateObject).__name__,
        )
        return None

    def readChannelVersionMapFromKeyVal(self) -> dict[str, str]:
        logger.debug(
            "Reading channel version map from Keyval key=%s",
            KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
        )
        valueObject = self.safeGetKeyValJson(KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR)
        if isinstance(valueObject, dict) and CHANNEL_VERSION_MAP_JSON_KEY_STR in valueObject:
            candidateObject = valueObject.get(CHANNEL_VERSION_MAP_JSON_KEY_STR)
        else:
            candidateObject = valueObject

        if not isinstance(candidateObject, dict):
            logger.debug(
                "Keyval channel version map missing or invalid key=%s valueType=%s",
                KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
                type(candidateObject).__name__,
            )
            return {}

        cleanChannelVersionMap = {
            channelStr: versionStr
            for channelStr, versionStr in candidateObject.items()
            if channelStr in CHROME_RELEASE_CHANNEL_LIST and isValidDottedVersion(versionStr)
        }
        logger.debug(
            "Keyval channel version map read key=%s rawChannelCount=%s validChannelCount=%s",
            KEY_VAL_CHANNEL_VERSION_MAP_KEY_STR,
            len(candidateObject),
            len(cleanChannelVersionMap),
        )
        return cleanChannelVersionMap

    def safeGetKeyValJson(self, keyStr: str) -> Any:
        try:
            valueObject = self.keyValStoreProxy.getJson(keyStr)
            logger.debug(
                "Safe Keyval JSON get completed key=%s found=%s valueType=%s",
                keyStr,
                valueObject is not None,
                type(valueObject).__name__,
            )
            return valueObject
        except (KeyValStoreProxyError, AttributeError):
            logger.debug("Safe Keyval JSON get failed key=%s", keyStr)
            return None

    def safeGetKeyValValue(self, keyStr: str) -> str | None:
        try:
            if hasattr(self.keyValStoreProxy, "getLargeValue"):
                valueObject = self.keyValStoreProxy.getLargeValue(keyStr)
            else:
                valueObject = self.keyValStoreProxy.getValue(keyStr)
            logger.debug(
                "Safe Keyval value get completed key=%s found=%s valueType=%s",
                keyStr,
                valueObject is not None,
                type(valueObject).__name__,
            )
            return valueObject
        except (KeyValStoreProxyError, AttributeError):
            logger.debug("Safe Keyval value get failed key=%s", keyStr)
            return None

    def saveChangedKeyValJson(self, keyStr: str, valueObject: Any) -> bool:
        """Save to Keyval unless this service has already saved the same value.

        Public KeyVal stores the pool in hundreds of chunks, one request each.
        """
        if self._savedKeyValJsonDict.get(keyStr) == valueObject:
            logger.debug("Keyval JSON set skipped key=%s reason=unchanged", keyStr)
            return True

        savedBool = self.safeSetKeyValJson(keyStr, valueObject)
        if savedBool:
            self._savedKeyValJsonDict[keyStr] = valueObject
        return savedBool

    def safeSetKeyValJson(self, keyStr: str, valueObject: Any) -> bool:
        try:
            savedBool = bool(self.keyValStoreProxy.setJson(keyStr, valueObject))
            logger.debug(
                "Safe Keyval JSON set completed key=%s saved=%s valueType=%s",
                keyStr,
                savedBool,
                type(valueObject).__name__,
            )
            return savedBool
        except (KeyValStoreProxyError, AttributeError):
            logger.debug("Safe Keyval JSON set failed key=%s", keyStr)
            return False

    def safeSetKeyValValue(self, keyStr: str, valueStr: str) -> bool:
        try:
            if hasattr(self.keyValStoreProxy, "setLargeValue"):
                savedBool = bool(self.keyValStoreProxy.setLargeValue(keyStr, valueStr))
            else:
                savedBool = bool(self.keyValStoreProxy.setValue(keyStr, valueStr))
            logger.debug(
                "Safe Keyval value set completed key=%s saved=%s charCount=%s",
                keyStr,
                savedBool,
                len(valueStr),
            )
            return savedBool
        except (KeyValStoreProxyError, AttributeError):
            logger.debug("Safe Keyval value set failed key=%s", keyStr)
            return False

    def runTimedOperation(
        self,
        operationNameStr: str,
        operationFunc: Callable[[], ResultType],
    ) -> ResultType:
        timer = logger.startTimer(operationNameStr)
        try:
            try:
                resultObject = operationFunc()
            except Exception as exc:
                self.saveCallTiming(operationNameStr, timer.elapsedSeconds, exc)
                raise

            if operationNameStr in {"latest", "random", "latestByChannel"}:
                logger.info(
                    "[run] selected user-agent%s: %r operation=%s",
                    " list" if isinstance(resultObject, list) else "",
                    resultObject,
                    operationNameStr,
                )
            self.saveCallTiming(operationNameStr, timer.elapsedSeconds)
            return resultObject
        finally:
            timer.stop()

    def saveCallTiming(
        self,
        operationNameStr: str,
        durationSecondFloat: float,
        errorObject: Exception | None = None,
    ) -> None:
        roundedDurationSecondFloat = round(durationSecondFloat, 2)
        roundedDurationMillisecondFloat = round(durationSecondFloat * 1000, 2)
        callTimingDict: dict[str, object] = {
            TIMING_OPERATION_JSON_KEY_STR: operationNameStr,
            TIMING_DURATION_SECOND_JSON_KEY_STR: roundedDurationSecondFloat,
            TIMING_DURATION_MILLISECOND_JSON_KEY_STR: roundedDurationMillisecondFloat,
            TIMING_SUCCESS_BOOL_JSON_KEY_STR: errorObject is None,
            TIMING_ERROR_TYPE_JSON_KEY_STR: (
                None if errorObject is None else type(errorObject).__name__
            ),
            TIMING_FINISHED_AT_UNIX_SECOND_JSON_KEY_STR: time.time(),
        }
        self.chromeUserAgentPoolRepo.saveCallTiming(callTimingDict)
        logger.debug(
            "Operation timing recorded operation=%s durationSecond=%.2f success=%s errorType=%s",
            operationNameStr,
            roundedDurationSecondFloat,
            errorObject is None,
            None if errorObject is None else type(errorObject).__name__,
        )
        logger.info(
            "Total run time: %.2f seconds operation=%s",
            roundedDurationSecondFloat,
            operationNameStr,
        )

    def buildResultWithTiming(self, resultObject: Any) -> dict[str, Any]:
        return {
            TIMING_RESULT_JSON_KEY_STR: resultObject,
            TIMING_TIMING_JSON_KEY_STR: self.lastTiming(),
        }

    def getKeyValGetUrlForLog(self, keyStr: str) -> str | None:
        try:
            return self.keyValStoreProxy.buildSafeGetUrlForLog(keyStr)
        except AttributeError:
            return None

    def getKeyValChunkGetUrlListForLog(
        self,
        keyStr: str,
        valueStr: str,
    ) -> list[str | None]:
        try:
            if not self.keyValStoreProxy.isPublicKeyValUrlMode():
                return []
            chunkSizeInt = self.keyValStoreProxy.getPublicValueChunkSize()
            chunkCountInt = (len(valueStr) + chunkSizeInt - 1) // chunkSizeInt
            if chunkCountInt <= 1:
                return []
            return self.keyValStoreProxy.buildSafeChunkGetUrlListForLog(
                keyStr,
                chunkCountInt,
            )
        except AttributeError:
            return []

    def chooseRandomUserAgentList(
        self,
        userAgentList: Sequence[str],
        resultCount: int,
        previousUserAgentStr: str | None = None,
    ) -> list[str]:
        """Choose up to ``resultCount`` different values that vary as much as possible.

        Every Chrome version is used once before any is used again, and each value gets
        the platform family, then the platform, used least so far. The first value is
        not the previous one when there is another.
        """
        # Chrome version -> platform family -> platform -> user agent.
        remainingMap: dict[str, dict[str, dict[str, str]]] = {}
        for userAgentStr in userAgentList:
            partTuple = parseChromeUserAgent(userAgentStr)
            if partTuple is not None:
                platformFragmentStr, chromeVersionStr = partTuple
                familyMap = remainingMap.setdefault(chromeVersionStr, {})
                familyStr = getDesktopPlatformFamily(platformFragmentStr)
                familyMap.setdefault(familyStr, {})[platformFragmentStr] = userAgentStr

        poolSizeInt = sum(
            len(platformMap)
            for familyMap in remainingMap.values()
            for platformMap in familyMap.values()
        )
        logger.debug(
            "Random user-agent batch pool prepared originalPoolSize=%s candidatePoolSize=%s chromeVersionCount=%s",
            len(userAgentList),
            poolSizeInt,
            len(remainingMap),
        )

        # At least two, so there is another value when the first is the previous one.
        wantedCountInt = min(max(resultCount, 2), poolSizeInt)
        useCounter: Counter[str] = Counter()
        selectedUserAgentList: list[str] = []
        while len(selectedUserAgentList) < wantedCountInt:
            for chromeVersionStr in islice(
                self.iterateRandomVersion(remainingMap),
                wantedCountInt - len(selectedUserAgentList),
            ):
                familyMap = remainingMap[chromeVersionStr]
                familyStr = chooseLeastUsed(familyMap, useCounter, self.randomGenerator)
                platformMap = familyMap[familyStr]
                platformFragmentStr = chooseLeastUsed(
                    platformMap, useCounter, self.randomGenerator
                )
                selectedUserAgentList.append(platformMap.pop(platformFragmentStr))
                if not platformMap:
                    del familyMap[familyStr]
                if not familyMap:
                    del remainingMap[chromeVersionStr]

        if len(selectedUserAgentList) > 1 and selectedUserAgentList[0] == previousUserAgentStr:
            selectedUserAgentList[:2] = reversed(selectedUserAgentList[:2])

        return selectedUserAgentList[:resultCount]

    def chooseNextRandomUserAgent(
        self,
        userAgentList: Sequence[str],
        previousUserAgentStr: str | None = None,
    ) -> str:
        """Choose one value, and not the previous one when there is another."""
        uniqueUserAgentList = list(dict.fromkeys(userAgentList))
        candidateUserAgentList = [
            userAgentStr
            for userAgentStr in uniqueUserAgentList
            if userAgentStr != previousUserAgentStr
        ] or uniqueUserAgentList
        logger.debug(
            "Random user-agent candidate pool prepared originalPoolSize=%s candidatePoolSize=%s hadLastRandom=%s previousExcluded=%s",
            len(userAgentList),
            len(candidateUserAgentList),
            previousUserAgentStr is not None,
            len(candidateUserAgentList) < len(uniqueUserAgentList),
        )
        return self.chooseRandomUserAgent(candidateUserAgentList)

    def chooseRandomUserAgent(self, userAgentList: Sequence[str]) -> str:
        if not userAgentList:
            raise ChromeUserAgentPoolUnavailableError(
                "No valid Chrome user-agent strings are available."
            )

        familyUserAgentMap: dict[str, list[str]] = defaultdict(list)
        for userAgentStr in userAgentList:
            familyStr = getDesktopPlatformFamily(userAgentStr)
            familyUserAgentMap[familyStr].append(userAgentStr)

        preferredFamilyList = [
            familyStr
            for familyStr in SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT
            if familyStr in familyUserAgentMap
        ]
        familyList = preferredFamilyList or list(familyUserAgentMap.keys())
        selectedFamilyStr = self.randomGenerator.choice(familyList)
        selectedUserAgentStr = self.randomGenerator.choice(familyUserAgentMap[selectedFamilyStr])
        logger.debug(
            "Random user-agent family selected family=%s familyCandidateCount=%s familyCount=%s",
            selectedFamilyStr,
            len(familyUserAgentMap[selectedFamilyStr]),
            len(familyList),
        )
        return selectedUserAgentStr

    def sliceUserAgentResult(
        self,
        userAgentList: Sequence[str],
        count: int | None,
    ) -> str | list[str]:
        if not userAgentList:
            raise ChromeUserAgentPoolUnavailableError(
                "No valid Chrome user-agent strings are available."
            )

        self.validateCount(count)
        if count is None:
            return userAgentList[0]

        if count <= 0:
            return []

        return list(userAgentList[:count])

    def validateCount(self, count: int | None) -> None:
        if count is not None and not isinstance(count, int):
            raise ValueError("count must be an integer.")

    def resolveRandomReleaseChannelList(
        self,
        channelStr: str | None,
        releaseChannelList: str | Sequence[str] | None,
    ) -> list[str]:
        if channelStr is not None and releaseChannelList is not None:
            raise ValueError("Use either channelStr or releaseChannelList, not both.")

        if channelStr is not None:
            return [self.normalizeChannel(channelStr)]

        return self.normalizeReleaseChannelList(releaseChannelList)

    def normalizeReleaseChannelList(
        self,
        releaseChannelList: str | Sequence[str] | None,
    ) -> list[str]:
        if releaseChannelList is None:
            return []

        rawChannelList = (
            [releaseChannelList]
            if isinstance(releaseChannelList, str)
            else list(releaseChannelList)
        )
        if not rawChannelList:
            raise ValueError("releaseChannelList must include at least one channel.")

        cleanChannelList: list[str] = []
        for channelStr in rawChannelList:
            cleanChannelStr = self.normalizeChannel(channelStr)
            if cleanChannelStr not in cleanChannelList:
                cleanChannelList.append(cleanChannelStr)

        return cleanChannelList

    def normalizeChannel(self, channelStr: str) -> str:
        if not isinstance(channelStr, str) or not channelStr.strip():
            raise ValueError("Chrome release channel must be a non-empty string.")

        cleanChannelStr = channelStr.strip().lower()
        for supportedChannelStr in CHROME_RELEASE_CHANNEL_LIST:
            if cleanChannelStr == supportedChannelStr.lower():
                return supportedChannelStr

        raise ValueError(
            "Unsupported Chrome release channel. "
            f"Use one of: {', '.join(CHROME_RELEASE_CHANNEL_LIST)}."
        )

    def normalizePlatformFamilyList(
        self,
        platformFamilyList: str | Sequence[str] | None,
    ) -> list[str]:
        if platformFamilyList is None:
            return []

        rawPlatformFamilyList = (
            [platformFamilyList]
            if isinstance(platformFamilyList, str)
            else list(platformFamilyList)
        )
        if not rawPlatformFamilyList:
            raise ValueError(
                "platformFamilyList must include at least one desktop platform family."
            )

        cleanPlatformFamilyList: list[str] = []
        supportedPlatformFamilyMap = {
            familyStr.lower(): familyStr
            for familyStr in SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT
        }
        for platformFamilyStr in rawPlatformFamilyList:
            if not isinstance(platformFamilyStr, str) or not platformFamilyStr.strip():
                raise ValueError(
                    "Desktop platform family must be a non-empty string."
                )

            cleanPlatformFamilyStr = supportedPlatformFamilyMap.get(
                platformFamilyStr.strip().lower()
            )
            if cleanPlatformFamilyStr is None:
                raise ValueError(
                    "Unsupported desktop platform family. "
                    f"Use one of: {', '.join(SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT)}."
                )

            if cleanPlatformFamilyStr not in cleanPlatformFamilyList:
                cleanPlatformFamilyList.append(cleanPlatformFamilyStr)

        return cleanPlatformFamilyList

    def getPlatformFragmentListByFamilyList(
        self,
        platformFamilyList: Sequence[str],
    ) -> list[str] | None:
        if not platformFamilyList:
            return None

        platformFragmentList: list[str] = []
        for platformFamilyStr in platformFamilyList:
            platformFragmentList.extend(
                SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_BY_FAMILY_DICT[platformFamilyStr]
            )

        return platformFragmentList

    def filterUserAgentListByPlatformFamily(
        self,
        userAgentList: Sequence[str],
        platformFamilyList: Sequence[str],
    ) -> list[str]:
        if not platformFamilyList:
            return list(userAgentList)

        platformFamilySet = set(platformFamilyList)
        return [
            userAgentStr
            for userAgentStr in userAgentList
            if (
                isValidChromeUserAgent(userAgentStr)
                and getDesktopPlatformFamily(userAgentStr) in platformFamilySet
            )
        ]
