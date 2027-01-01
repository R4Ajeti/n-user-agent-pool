import json
import os
import random
import sys
import tempfile
import unittest
import io
import logging
from collections import Counter
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    CORE_LOGGER_NAME_STR,
    KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
    KEY_VAL_PUBLIC_BASE_URL_STR,
    KEY_VAL_USER_AGENT_LIST_KEY_STR,
    MAX_CHROME_VERSION_COUNT_INT,
    SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST,
    TIMING_DURATION_MILLISECOND_JSON_KEY_STR,
    TIMING_DURATION_SECOND_JSON_KEY_STR,
    TIMING_ERROR_TYPE_JSON_KEY_STR,
    TIMING_OPERATION_JSON_KEY_STR,
    TIMING_RESULT_JSON_KEY_STR,
    TIMING_SUCCESS_BOOL_JSON_KEY_STR,
    TIMING_TIMING_JSON_KEY_STR,
    USER_AGENT_HISTORY_BACKEND_ENV_STR,
    USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR,
    USER_AGENT_LIST_JSON_KEY_STR,
)
from n_user_agent.core.helper.dotted_version_format_helper import sortDottedVersionList
from n_user_agent.core.helper.user_agent_format_helper import (
    extractChromeVersionFromUserAgent,
    getDesktopPlatformFamily,
    isValidChromeUserAgent,
    parseChromeUserAgent,
)
from n_user_agent.core.proxy.firebase_realtime_database_history_proxy import (
    FirebaseRealtimeDatabaseHistoryProxyError,
)
from n_user_agent.core.proxy.chrome_for_testing_version_proxy import ChromeForTestingVersionProxyError
from n_user_agent.core.proxy.key_val_store_proxy import KeyValStoreProxy
from n_user_agent.core.service.chrome_user_agent_pool_error import ChromeUserAgentPoolUnavailableError
from n_user_agent.core.repo.chrome_user_agent_pool_repo import ChromeUserAgentPoolRepo
from n_user_agent.core.service.chrome_user_agent_pool_service import ChromeUserAgentPoolService


class FakeChromeForTestingVersionProxy:
    def __init__(
        self,
        versionList=None,
        channelVersionMap=None,
        shouldRaiseBool=False,
    ) -> None:
        self.versionList = versionList or []
        self.channelVersionMapValue = channelVersionMap or {
            "Stable": "150.0.7871.46",
            "Beta": "151.0.7922.10",
            "Dev": "151.0.7912.0",
            "Canary": "152.0.7934.0",
        }
        self.shouldRaiseBool = shouldRaiseBool

    def fetchLatestChromeVersionList(self):
        if self.shouldRaiseBool:
            raise ChromeForTestingVersionProxyError("remote failed")
        return list(self.versionList)

    def fetchLatestChannelVersionMap(self):
        if self.shouldRaiseBool:
            raise ChromeForTestingVersionProxyError("remote failed")
        return dict(self.channelVersionMapValue)


class FakeKeyValStoreProxy:
    def __init__(self, initialStore=None) -> None:
        self.store = dict(initialStore or {})

    def getJson(self, keyStr):
        return self.store.get(keyStr)

    def setJson(self, keyStr, valueObject):
        self.store[keyStr] = valueObject
        return True

    def getValue(self, keyStr):
        return self.store.get(keyStr)

    def setValue(self, keyStr, valueStr):
        self.store[keyStr] = valueStr
        return True

    def buildSafeGetUrlForLog(self, keyStr):
        return f"https://api.keyval.org/get/fake-{keyStr}"


class FirstChoiceRandom:
    def choice(self, valueList):
        return valueList[0]


# Six major versions with ten builds each, newest first.
WIDE_VERSION_LIST = [
    f"{majorInt}.0.{majorInt * 50 + buildInt}.0"
    for majorInt in range(155, 149, -1)
    for buildInt in range(9, -1, -1)
]
PLATFORM_COUNT_INT = len(SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST)


def getVersionList(userAgentList):
    return [extractChromeVersionFromUserAgent(value) for value in userAgentList]


class FakeUserAgentHistoryProxy:
    def __init__(self, shouldRaiseBool=False) -> None:
        self.shouldRaiseBool = shouldRaiseBool
        self.historyRecordList = []

    def appendHistoryRecord(self, historyRecordDict):
        if self.shouldRaiseBool:
            raise FirebaseRealtimeDatabaseHistoryProxyError("history failed")
        self.historyRecordList.append(dict(historyRecordDict))
        return True


class ChromeUserAgentPoolServiceTest(unittest.TestCase):
    def testSelectedUserAgentLogsRespectEnvironmentLevel(self) -> None:
        logger = logging.getLogger(CORE_LOGGER_NAME_STR)
        previousHandlerList = list(logger.handlers)
        previousLevelInt = logger.level
        previousPropagateBool = logger.propagate
        try:
            for levelStr in ("info", "debug", "warning", "error"):
                with self.subTest(level=levelStr):
                    output = io.StringIO()
                    handler = logging.StreamHandler(output)
                    logger.handlers = [handler]
                    with patch.dict(os.environ, {"LOGGER": levelStr, "DEBUGGING": ""}):
                        service = self.buildService()
                        selectedUserAgentStr = service.random()
                    logTextStr = output.getvalue()
                    if levelStr in {"info", "debug"}:
                        self.assertIn("[run] selected user-agent:", logTextStr)
                        self.assertIn(selectedUserAgentStr, logTextStr)
                        self.assertEqual(logTextStr.count("[run] selected user-agent:"), 1)
                    else:
                        self.assertEqual(logTextStr, "")
                    self.assertEqual("Random user-agent requested" in logTextStr, levelStr == "debug")
        finally:
            logger.handlers = previousHandlerList
            logger.setLevel(previousLevelInt)
            logger.propagate = previousPropagateBool

    def testLatestLogsSelectedListAtInfo(self) -> None:
        service = self.buildService()
        with self.assertLogs(CORE_LOGGER_NAME_STR, level="INFO") as logContext:
            userAgentList = service.latest(2)
        logTextStr = "\n".join(logContext.output)
        self.assertIn("[run] selected user-agent list:", logTextStr)
        for userAgentStr in userAgentList:
            self.assertIn(userAgentStr, logTextStr)

    def buildService(
        self,
        versionList=None,
        keyValStore=None,
        shouldRaiseBool=False,
        randomGenerator=None,
        firebaseRealtimeDatabaseHistoryProxy=None,
    ):
        return ChromeUserAgentPoolService(
            chromeForTestingVersionProxy=FakeChromeForTestingVersionProxy(
                versionList=versionList or [
                    "149.0.7000.1",
                    "150.0.7871.46",
                    "151.0.7922.10",
                ],
                shouldRaiseBool=shouldRaiseBool,
            ),
            keyValStoreProxy=keyValStore or FakeKeyValStoreProxy(),
            firebaseRealtimeDatabaseHistoryProxy=firebaseRealtimeDatabaseHistoryProxy,
            chromeUserAgentPoolRepo=ChromeUserAgentPoolRepo(),
            randomGenerator=randomGenerator or random.Random(7),
        )

    def buildRealKeyValStore(self):
        return KeyValStoreProxy(
            baseUrlStr="https://keyval.example.invalid", authTokenStr="", namespaceStr=""
        )

    def testLatestReturnsOneLatestUserAgentString(self) -> None:
        service = self.buildService()
        userAgentStr = service.latest()
        self.assertIsInstance(userAgentStr, str)
        self.assertIn("Chrome/151.0.7922.10", userAgentStr)

    def testLatestCountReturnsRequestedNumberOfUserAgents(self) -> None:
        service = self.buildService()
        resultList = service.latest(5)
        self.assertEqual(5, len(resultList))
        self.assertTrue(all("Chrome/" in userAgentStr for userAgentStr in resultList))

    def testLatestCountLargerThanAvailableListIsSafe(self) -> None:
        service = self.buildService(versionList=["150.0.7871.46"])
        resultList = service.latest(999)
        self.assertLess(len(resultList), 999)
        self.assertGreater(len(resultList), 1)

    def testRandomReturnsValidUserAgentString(self) -> None:
        service = self.buildService()
        userAgentStr = service.random()
        self.assertIsInstance(userAgentStr, str)
        self.assertIn("Chrome/", userAgentStr)
        self.assertIn("Safari/537.36", userAgentStr)

    def testRandomDoesNotReturnSameUserAgentTwiceWhenAlternativesExist(self) -> None:
        service = self.buildService()
        firstUserAgentStr = service.random()
        secondUserAgentStr = service.random()
        self.assertNotEqual(firstUserAgentStr, secondUserAgentStr)

    def testRandomSavesLastUserAgentInKeyVal(self) -> None:
        keyValStore = FakeKeyValStoreProxy()
        service = self.buildService(keyValStore=keyValStore)
        userAgentStr = service.random()
        self.assertEqual(userAgentStr, keyValStore.store[KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR])

    def testRandomAppendsHistoryWhenFirebaseRealtimeBackendEnabled(self) -> None:
        previousBackendStr = os.environ.get(USER_AGENT_HISTORY_BACKEND_ENV_STR)
        os.environ[USER_AGENT_HISTORY_BACKEND_ENV_STR] = (
            USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR
        )
        historyProxy = FakeUserAgentHistoryProxy()
        try:
            service = self.buildService(
                firebaseRealtimeDatabaseHistoryProxy=historyProxy,
            )
            userAgentStr = service.random()
        finally:
            if previousBackendStr is None:
                os.environ.pop(USER_AGENT_HISTORY_BACKEND_ENV_STR, None)
            else:
                os.environ[USER_AGENT_HISTORY_BACKEND_ENV_STR] = previousBackendStr

        self.assertEqual(1, len(historyProxy.historyRecordList))
        self.assertEqual(userAgentStr, historyProxy.historyRecordList[0]["userAgent"])
        self.assertEqual("random", historyProxy.historyRecordList[0]["sourceMethod"])
        self.assertEqual(1, len(service.history()))

    def testRandomIgnoresHistoryPersistenceFailure(self) -> None:
        previousBackendStr = os.environ.get(USER_AGENT_HISTORY_BACKEND_ENV_STR)
        os.environ[USER_AGENT_HISTORY_BACKEND_ENV_STR] = (
            USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR
        )
        try:
            service = self.buildService(
                firebaseRealtimeDatabaseHistoryProxy=FakeUserAgentHistoryProxy(
                    shouldRaiseBool=True
                ),
            )
            userAgentStr = service.random()
        finally:
            if previousBackendStr is None:
                os.environ.pop(USER_AGENT_HISTORY_BACKEND_ENV_STR, None)
            else:
                os.environ[USER_AGENT_HISTORY_BACKEND_ENV_STR] = previousBackendStr

        self.assertIn("Chrome/", userAgentStr)
        self.assertEqual(1, len(service.history()))

    def testRandomSupportsReleaseChannelCountAndPlatformOptions(self) -> None:
        service = self.buildService(randomGenerator=FirstChoiceRandom())

        userAgentStr = service.random(
            releaseChannelList=["Stable", "Canary"],
            count=1,
            platformFamilyList=["Linux"],
        )

        self.assertIn("Chrome/152.0.7934.0", userAgentStr)
        self.assertIn("Linux", userAgentStr)
        self.assertNotIn("Windows NT", userAgentStr)

    def testRandomResultCountReturnsDifferentUserAgentsFromOneLookup(self) -> None:
        service = self.buildService()
        proxy = service.chromeForTestingVersionProxy
        with patch.object(
            proxy, "fetchLatestChannelVersionMap", wraps=proxy.fetchLatestChannelVersionMap
        ) as fetchMock:
            userAgentList = service.random(channelStr="Stable", resultCount=5)

        fetchMock.assert_called_once_with()
        self.assertEqual(5, len(userAgentList))
        self.assertEqual(5, len(set(userAgentList)))
        self.assertTrue(all("Chrome/150.0.7871.46" in value for value in userAgentList))

    def testRandomResultCountLargerThanPoolReturnsWholePoolOnce(self) -> None:
        service = self.buildService()
        userAgentList = service.random(
            channelStr="Stable", platformFamilyList="Windows", resultCount=999
        )
        poolList = service.getRandomCandidateUserAgentList("Stable", None, "Windows")
        self.assertEqual(sorted(poolList), sorted(userAgentList))

    def testRandomResultCountDoesNotRepeatAcrossCalls(self) -> None:
        service = self.buildService()
        previousUserAgentStr = service.random(channelStr="Stable", platformFamilyList="Windows")
        for _ in range(30):
            userAgentList = service.random(
                channelStr="Stable", platformFamilyList="Windows", resultCount=3
            )
            self.assertEqual(3, len(userAgentList))
            self.assertNotEqual(previousUserAgentStr, userAgentList[0])
            previousUserAgentStr = userAgentList[-1]
        self.assertNotEqual(
            previousUserAgentStr,
            service.random(channelStr="Stable", platformFamilyList="Windows"),
        )

    def testRandomResultCountSavesFinalValueAndEveryHistoryRecord(self) -> None:
        keyValStore = FakeKeyValStoreProxy()
        service = self.buildService(keyValStore=keyValStore)
        userAgentList = service.random(resultCount=4)
        self.assertEqual(
            userAgentList[-1], keyValStore.store[KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR]
        )
        self.assertEqual(
            userAgentList, [recordDict["userAgent"] for recordDict in service.history()]
        )

    def testRandomResultCountHandlesOneElementPoolAndDuplicateCacheValues(self) -> None:
        cachedUserAgentStr = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/150.0.7871.46 Safari/537.36"
        )
        service = self.buildService(shouldRaiseBool=True)
        service.chromeUserAgentPoolRepo.saveUserAgentList([cachedUserAgentStr] * 3)
        self.assertEqual([cachedUserAgentStr], service.random(resultCount=3))
        self.assertEqual([cachedUserAgentStr], service.random(resultCount=3))
        self.assertEqual(cachedUserAgentStr, service.random())

    def testRandomResultCountKeepsCandidateCountSeparate(self) -> None:
        service = self.buildService()
        self.assertIsInstance(service.random(count=5), str)
        userAgentList = service.random(count=2, resultCount=5)
        self.assertEqual(sorted(service.latest(2)), sorted(userAgentList))

    def testRandomResultCountOfOneStillReturnsList(self) -> None:
        userAgentList = self.buildService().random(resultCount=1)
        self.assertIsInstance(userAgentList, list)
        self.assertEqual(1, len(userAgentList))

    def testRandomResultCountRejectsTextAndSkipsLookupWhenNotPositive(self) -> None:
        service = self.buildService(shouldRaiseBool=True)
        for resultCount in (0, -1):
            with self.subTest(resultCount=resultCount):
                self.assertEqual([], service.random(resultCount=resultCount))
        with self.assertRaises(ValueError):
            service.random(resultCount="2")

    def testBatchReturnsTheWantedNumberFromEveryBuild(self) -> None:
        everyCombinationInt = len(WIDE_VERSION_LIST) * PLATFORM_COUNT_INT
        for resultCount, expectedInt in (
            (1, 1),
            (500, 500),
            (everyCombinationInt - 1, everyCombinationInt - 1),
            (everyCombinationInt + 1, everyCombinationInt),
            (sys.maxsize + 1, everyCombinationInt),
        ):
            with self.subTest(resultCount=resultCount):
                service = self.buildService(versionList=WIDE_VERSION_LIST)
                userAgentList = service.random(resultCount=resultCount)
                self.assertEqual(expectedInt, len(userAgentList))
                self.assertEqual(expectedInt, len(set(userAgentList)))

    def testBatchVariesVersionAndPlatformAsMuchAsPossible(self) -> None:
        for seedInt in range(10):
            with self.subTest(seed=seedInt):
                service = self.buildService(
                    versionList=WIDE_VERSION_LIST, randomGenerator=random.Random(seedInt)
                )
                userAgentList = service.random(resultCount=len(WIDE_VERSION_LIST))
                versionList = getVersionList(userAgentList)
                majorList = [versionStr.partition(".")[0] for versionStr in versionList]
                platformList = [parseChromeUserAgent(value)[0] for value in userAgentList]

                self.assertEqual(set(WIDE_VERSION_LIST), set(versionList))
                for startInt in range(0, len(majorList), 6):
                    self.assertEqual(6, len(set(majorList[startInt : startInt + 6])))
                self.assertEqual(
                    {"Windows": 20, "macOS": 20, "Linux": 20},
                    Counter(map(getDesktopPlatformFamily, platformList)),
                )
                # Every platform has been used once the largest family, six, has taken its turns.
                self.assertEqual(
                    set(SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST), set(platformList[:18])
                )

    def testSmallBatchesSpreadOverEveryMajorVersionAndDiffer(self) -> None:
        service = self.buildService(versionList=WIDE_VERSION_LIST)
        versionSetList = [
            set(getVersionList(service.random(resultCount=6))) for _ in range(10)
        ]
        for versionSet in versionSetList:
            self.assertEqual(6, len({versionStr.partition(".")[0] for versionStr in versionSet}))
        self.assertEqual(10, len(set(map(frozenset, versionSetList))))

    def testBatchCountKeepsToTheNewestUserAgents(self) -> None:
        service = self.buildService(versionList=WIDE_VERSION_LIST)
        newestPoolInt = MAX_CHROME_VERSION_COUNT_INT * PLATFORM_COUNT_INT
        # The 24 newest builds have 9 user agents each on Linux and Windows.
        for platformFamilyList, countList in (
            (None, (1, 20, newestPoolInt)),
            (["Linux", "Windows"], (1, 20, MAX_CHROME_VERSION_COUNT_INT * 9)),
        ):
            for count in countList:
                with self.subTest(count=count, platformFamilyList=platformFamilyList):
                    optionDict = {"count": count, "platformFamilyList": platformFamilyList}
                    userAgentList = service.random(**optionDict, resultCount=9999)
                    self.assertEqual(count, len(userAgentList))
                    self.assertEqual(
                        sorted(service.getRandomCandidateUserAgentList(**optionDict)),
                        sorted(userAgentList),
                    )

        # A small batch keeps to them as well, although the older builds would vary more.
        self.assertLessEqual(
            set(getVersionList(service.random(count=newestPoolInt, resultCount=6))),
            set(WIDE_VERSION_LIST[:MAX_CHROME_VERSION_COUNT_INT]),
        )

        # A batch can also reach further back than the pool that single values come from.
        userAgentList = service.random(count=newestPoolInt + PLATFORM_COUNT_INT, resultCount=9999)
        self.assertEqual(newestPoolInt + PLATFORM_COUNT_INT, len(userAgentList))
        self.assertEqual(
            set(WIDE_VERSION_LIST[: MAX_CHROME_VERSION_COUNT_INT + 1]),
            set(getVersionList(userAgentList)),
        )

    def testBatchKeepsToThePlatformFamily(self) -> None:
        service = self.buildService(versionList=WIDE_VERSION_LIST)
        userAgentList = service.random(platformFamilyList="Windows", resultCount=50)
        self.assertEqual(50, len(set(getVersionList(userAgentList))))
        self.assertEqual({"Windows"}, set(map(getDesktopPlatformFamily, userAgentList)))

    def testBatchOfOneDoesNotRepeatThePreviousValue(self) -> None:
        service = self.buildService()
        previousUserAgentStr = None
        for _ in range(30):
            [userAgentStr] = service.random(
                channelStr="Stable", platformFamilyList="Windows", resultCount=1
            )
            self.assertNotEqual(previousUserAgentStr, userAgentStr)
            previousUserAgentStr = userAgentStr

    def testBatchReadsTheFeedOnceAndSavesOnlyTheNewestBuilds(self) -> None:
        keyValStore = FakeKeyValStoreProxy()
        service = self.buildService(versionList=WIDE_VERSION_LIST, keyValStore=keyValStore)
        proxy = service.chromeForTestingVersionProxy
        with patch.object(
            proxy, "fetchLatestChromeVersionList", wraps=proxy.fetchLatestChromeVersionList
        ) as fetchMock:
            service.random(resultCount=500)

        fetchMock.assert_called_once_with()
        newestUserAgentList = service.generateUserAgents(
            WIDE_VERSION_LIST[:MAX_CHROME_VERSION_COUNT_INT]
        )
        self.assertEqual(newestUserAgentList, service.chromeUserAgentPoolRepo.getUserAgentList())
        self.assertEqual(
            newestUserAgentList,
            keyValStore.store[KEY_VAL_USER_AGENT_LIST_KEY_STR][USER_AGENT_LIST_JSON_KEY_STR],
        )

    def testBatchWithoutTheFeedUsesTheCachedPool(self) -> None:
        service = self.buildService(shouldRaiseBool=True)
        cachedUserAgentList = service.generateUserAgents(WIDE_VERSION_LIST[:3])
        service.chromeUserAgentPoolRepo.saveUserAgentList(cachedUserAgentList)
        self.assertEqual(
            sorted(cachedUserAgentList), sorted(service.random(resultCount=9999))
        )
        self.assertEqual(3, len(set(getVersionList(service.random(resultCount=3)))))

    def testBatchNeedsOnlyChoiceFromAnInjectedGenerator(self) -> None:
        userAgentList = self.buildService(
            versionList=WIDE_VERSION_LIST, randomGenerator=FirstChoiceRandom()
        ).random(resultCount=100)
        self.assertEqual(100, len(set(userAgentList)))

    def testSingleRandomStaysOnTheNewestBuilds(self) -> None:
        service = self.buildService(versionList=WIDE_VERSION_LIST)
        versionSet = set(getVersionList(service.random() for _ in range(40)))
        self.assertLessEqual(versionSet, set(WIDE_VERSION_LIST[:MAX_CHROME_VERSION_COUNT_INT]))

    def testRandomWithTimingSupportsResultCount(self) -> None:
        resultDict = self.buildService().randomWithTiming(resultCount=2)
        self.assertEqual(2, len(resultDict[TIMING_RESULT_JSON_KEY_STR]))

    def testRandomRejectsAmbiguousChannelOptions(self) -> None:
        service = self.buildService()

        with self.assertRaises(ValueError):
            service.random("Stable", releaseChannelList=["Beta"])

    def testServiceFallsBackToCachedKeyValDataWhenRemoteFails(self) -> None:
        cachedUserAgentStr = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/150.0.7871.46 Safari/537.36"
        )
        keyValStore = FakeKeyValStoreProxy(
            {
                "user_agent_pool_latest_user_agent_list": {
                    "userAgentList": [cachedUserAgentStr]
                }
            }
        )
        service = self.buildService(keyValStore=keyValStore, shouldRaiseBool=True)
        self.assertEqual(cachedUserAgentStr, service.latest())

    def testLatestVersionFallsBackToCachedKeyValDataWhenRemoteFails(self) -> None:
        cachedUserAgentStr = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/150.0.7871.46 Safari/537.36"
        )
        keyValStore = FakeKeyValStoreProxy(
            {
                "user_agent_pool_latest_user_agent_list": {
                    "userAgentList": [cachedUserAgentStr]
                }
            }
        )
        service = self.buildService(keyValStore=keyValStore, shouldRaiseBool=True)
        self.assertEqual("150.0.7871.46", service.latestVersion())

    @patch("n_user_agent.core.proxy.chrome_for_testing_version_proxy.openHappyEyeballsUrl")
    def testIncompleteChromeResponseUsesCachedPoolAndChannelVersions(self, urlopenMock) -> None:
        service = ChromeUserAgentPoolService(
            keyValStoreProxy=FakeKeyValStoreProxy(),
            chromeUserAgentPoolRepo=ChromeUserAgentPoolRepo(),
        )
        cachedUserAgentStr = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/150.0.7871.46 Safari/537.36"
        )
        service.chromeUserAgentPoolRepo.saveUserAgentList([cachedUserAgentStr])
        service.chromeUserAgentPoolRepo.saveChannelVersionMap({"Stable": "149.0.7000.1"})
        responseMock = urlopenMock.return_value.__enter__.return_value
        responseMock.read.side_effect = IncompleteRead(b'{"', 32)

        self.assertEqual(cachedUserAgentStr, service.latest())
        self.assertEqual("149.0.7000.1", service.latestVersion("Stable"))

    @patch("n_user_agent.core.proxy.chrome_for_testing_version_proxy.openHappyEyeballsUrl")
    def testIncompleteChromeResponseWithoutCacheRaisesUnavailable(self, urlopenMock) -> None:
        service = ChromeUserAgentPoolService(
            keyValStoreProxy=FakeKeyValStoreProxy(),
            chromeUserAgentPoolRepo=ChromeUserAgentPoolRepo(),
        )
        responseMock = urlopenMock.return_value.__enter__.return_value
        responseMock.read.side_effect = IncompleteRead(b'{"', 32)

        with self.assertRaises(ChromeUserAgentPoolUnavailableError):
            service.latest()

    @patch("n_user_agent.core.proxy.chrome_for_testing_version_proxy.openHappyEyeballsUrl")
    def testRepeatedCallsShareOneDownload(self, openUrlMock) -> None:
        responseMock = openUrlMock.return_value.__enter__.return_value
        responseMock.headers = {"Cache-Control": "max-age=600"}
        responseMock.read.return_value = json.dumps(
            {"channels": {"Stable": {"version": "150.0.7871.46"}}}
        ).encode()
        service = ChromeUserAgentPoolService(
            keyValStoreProxy=FakeKeyValStoreProxy(),
            chromeUserAgentPoolRepo=ChromeUserAgentPoolRepo(),
        )
        for _ in range(5):
            self.assertIn("Chrome/150.0.7871.46", service.random(channelStr="Stable"))
        self.assertEqual(1, openUrlMock.call_count)

    @patch("n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl")
    def testRandomSurvivesAnInterruptedKeyValServer(self, openUrlMock) -> None:
        openUrlMock.side_effect = IncompleteRead(b"ab", 9)
        service = self.buildService(keyValStore=self.buildRealKeyValStore())
        self.assertIn("Chrome/150.0.7871.46", service.random(channelStr="Stable"))

    @patch("n_user_agent.core.proxy.key_val_store_proxy.openHappyEyeballsUrl")
    def testRandomSurvivesAMalformedKeyValChunkMarker(self, openUrlMock) -> None:
        # "²" is a digit to str.isdigit(), but int() rejects it.
        responseMock = openUrlMock.return_value.__enter__.return_value
        responseMock.read.return_value = json.dumps(
            {"status": "SUCCESS", "val": "chunked:²"}
        ).encode()
        keyValStore = KeyValStoreProxy(
            baseUrlStr=KEY_VAL_PUBLIC_BASE_URL_STR, authTokenStr="", namespaceStr="unit-test"
        )
        service = self.buildService(keyValStore=keyValStore)
        self.assertIn("Chrome/150.0.7871.46", service.random(channelStr="Stable"))
        self.assertIn("Chrome/", service.random())

    def testUnchangedValueIsSavedToKeyValOnce(self) -> None:
        keyValStore = FakeKeyValStoreProxy()
        service = self.buildService(keyValStore=keyValStore)
        with patch.object(keyValStore, "setJson", side_effect=[False, True, True]) as setJsonMock:
            # The first save is rejected, so the second call tries again.
            for expectedSaveCount in (1, 2, 2):
                service.channelVersionMap()
                self.assertEqual(expectedSaveCount, setJsonMock.call_count)

            changedVersionMap = {"Stable": "153.0.8000.1"}
            service.chromeForTestingVersionProxy.channelVersionMapValue = changedVersionMap
            service.channelVersionMap()
        self.assertEqual(3, setJsonMock.call_count)
        self.assertEqual({"channelVersionMap": changedVersionMap}, setJsonMock.call_args.args[1])

    def testUnchangedPoolIsSavedToKeyValOnce(self) -> None:
        keyValStore = FakeKeyValStoreProxy()
        service = self.buildService(keyValStore=keyValStore)
        with patch.object(keyValStore, "setJson", wraps=keyValStore.setJson) as setJsonMock:
            service.random()
            service.latest(2)
        self.assertEqual(1, setJsonMock.call_count)

    def testUnchangedFeedIsSortedBuiltAndCheckedOnce(self) -> None:
        service = self.buildService(versionList=WIDE_VERSION_LIST)
        serviceModuleStr = "n_user_agent.core.service.chrome_user_agent_pool_service"
        with patch(
            f"{serviceModuleStr}.sortDottedVersionList", wraps=sortDottedVersionList
        ) as sortMock, patch(
            f"{serviceModuleStr}.isValidChromeUserAgent", wraps=isValidChromeUserAgent
        ) as checkMock, patch.object(
            service, "generateUserAgents", wraps=service.generateUserAgents
        ) as generateMock:
            firstUserAgentList = service.latest(3)
            sortCountInt, checkCountInt = sortMock.call_count, checkMock.call_count
            for _ in range(3):
                self.assertEqual(firstUserAgentList, service.latest(3))
                self.assertEqual(WIDE_VERSION_LIST[0], service.latestVersion())
            self.assertEqual(sortCountInt, sortMock.call_count)
            self.assertEqual(checkCountInt, checkMock.call_count)
            self.assertEqual(1, generateMock.call_count)

            # A changed feed is read in full again.
            newerVersionStr = "156.0.7900.0"
            service.chromeForTestingVersionProxy.versionList = [
                *WIDE_VERSION_LIST,
                newerVersionStr,
            ]
            self.assertIn(f"Chrome/{newerVersionStr}", service.latest())
            self.assertEqual(newerVersionStr, service.latestVersion())
            self.assertEqual(2, generateMock.call_count)

    def testCallerMayChangeWhatALookupReturns(self) -> None:
        service = self.buildService(versionList=WIDE_VERSION_LIST)
        expectedVersionList = service.fetchLatestChromeVersions(None)
        expectedUserAgentList = service.latest(999)
        for _ in range(2):
            userAgentList, versionList = service.getFreshOrCachedPool()
            self.assertEqual(expectedUserAgentList, userAgentList)
            self.assertEqual(expectedVersionList, versionList)
            userAgentList.clear()
            versionList.clear()
            service.fetchLatestChromeVersions().clear()
            service.latest(999).clear()

    def testProxyThatChangesItsOwnListIsNoticed(self) -> None:
        service = self.buildService()
        sharedVersionList = ["150.0.7871.46"]
        proxy = service.chromeForTestingVersionProxy
        with patch.object(proxy, "fetchLatestChromeVersionList", return_value=sharedVersionList):
            self.assertEqual("150.0.7871.46", service.latestVersion())
            sharedVersionList.append("151.0.7922.10")
            self.assertEqual("151.0.7922.10", service.latestVersion())
            self.assertIn("Chrome/151.0.7922.10", service.latest())

    def testMissingLastRandomUserAgentIsReadOnce(self) -> None:
        keyValStore = FakeKeyValStoreProxy()
        service = self.buildService(keyValStore=keyValStore)
        with patch.object(keyValStore, "getJson", wraps=keyValStore.getJson) as getJsonMock:
            service.random()
        getJsonMock.assert_not_called()

    def testLastRandomUserAgentStoredAsJsonIsNotRepeated(self) -> None:
        # This generator repeats its choice unless the last value is excluded.
        previousUserAgentStr = self.buildService(randomGenerator=FirstChoiceRandom()).random()
        for valueObject in (previousUserAgentStr, {"userAgent": previousUserAgentStr}):
            keyValStore = self.buildRealKeyValStore()
            service = self.buildService(
                keyValStore=keyValStore, randomGenerator=FirstChoiceRandom()
            )
            with self.subTest(value=valueObject), patch.object(
                keyValStore, "getValue", return_value=json.dumps(valueObject)
            ), patch.object(keyValStore, "setValue", return_value=True):
                self.assertNotEqual(previousUserAgentStr, service.random())

    def testInvalidCountIsRejectedBeforeALookup(self) -> None:
        # A lookup would raise ChromeUserAgentPoolUnavailableError on this service.
        service = self.buildService(shouldRaiseBool=True)
        for callFunc in (
            lambda: service.latest("2"),
            lambda: service.latestByChannel("Stable", "2"),
            lambda: service.random(count="2"),
            lambda: service.random(channelStr="Stable", count="2"),
            lambda: service.history("2"),
        ):
            with self.assertRaises(ValueError):
                callFunc()

    def testInvalidRemoteResponsesRaiseWhenNoCacheExists(self) -> None:
        service = self.buildService(versionList=["invalid", "", None])
        with self.assertRaises(ChromeUserAgentPoolUnavailableError):
            service.latest()

    def testFeedVersionOfAbsurdLengthIsIgnored(self) -> None:
        service = self.buildService(versionList=["150.0.7871.46", "151.0.1." + "9" * 5000])
        self.assertIn("Chrome/150.0.7871.46", service.latest())
        self.assertEqual("150.0.7871.46", service.latestVersion())

    def testGeneratedUserAgentsContainValidChromeVersions(self) -> None:
        service = self.buildService()
        resultList = service.generateUserAgents(["150.0.7871.46"])
        self.assertTrue(resultList)
        self.assertTrue(
            all("Chrome/150.0.7871.46" in userAgentStr for userAgentStr in resultList)
        )

    def testLatestByChannelUsesChannelVersion(self) -> None:
        service = self.buildService()
        userAgentStr = service.latestByChannel("Canary")
        self.assertIn("Chrome/152.0.7934.0", userAgentStr)

    def testChannelVersionMapReturnsSupportedChannels(self) -> None:
        service = self.buildService()
        self.assertEqual(
            {
                "Stable": "150.0.7871.46",
                "Beta": "151.0.7922.10",
                "Dev": "151.0.7912.0",
                "Canary": "152.0.7934.0",
            },
            service.channelVersionMap(),
        )

    def testLatestRecordsTimingMetadata(self) -> None:
        service = self.buildService()
        service.latest()

        timingDict = service.lastTiming()
        self.assertIsNotNone(timingDict)
        self.assertEqual("latest", timingDict[TIMING_OPERATION_JSON_KEY_STR])
        self.assertTrue(timingDict[TIMING_SUCCESS_BOOL_JSON_KEY_STR])
        self.assertGreaterEqual(timingDict[TIMING_DURATION_SECOND_JSON_KEY_STR], 0)
        self.assertEqual(
            round(timingDict[TIMING_DURATION_SECOND_JSON_KEY_STR], 2),
            timingDict[TIMING_DURATION_SECOND_JSON_KEY_STR],
        )
        self.assertGreaterEqual(timingDict[TIMING_DURATION_MILLISECOND_JSON_KEY_STR], 0)

    def testRandomWithTimingReturnsResultAndTiming(self) -> None:
        service = self.buildService()
        resultDict = service.randomWithTiming()

        self.assertIn("Chrome/", resultDict[TIMING_RESULT_JSON_KEY_STR])
        self.assertEqual(
            "random",
            resultDict[TIMING_TIMING_JSON_KEY_STR][TIMING_OPERATION_JSON_KEY_STR],
        )

    def testTimingHistoryTracksEachGenerationCall(self) -> None:
        service = self.buildService()
        service.latest()
        service.random()
        service.latestByChannel("Stable")

        historyList = service.timingHistory()
        self.assertEqual(
            ["latest", "random", "latestByChannel"],
            [timingDict[TIMING_OPERATION_JSON_KEY_STR] for timingDict in historyList],
        )

    def testFailedCallRecordsErrorTiming(self) -> None:
        service = self.buildService(versionList=["invalid", "", None])

        with self.assertRaises(ChromeUserAgentPoolUnavailableError):
            service.latest()

        timingDict = service.lastTiming()
        self.assertFalse(timingDict[TIMING_SUCCESS_BOOL_JSON_KEY_STR])
        self.assertEqual(
            "ChromeUserAgentPoolUnavailableError",
            timingDict[TIMING_ERROR_TYPE_JSON_KEY_STR],
        )

    def testDebugLogsExplainRandomFlow(self) -> None:
        service = self.buildService()

        with self.assertLogs(CORE_LOGGER_NAME_STR, level="DEBUG") as logContext:
            service.random()

        logTextStr = "\n".join(logContext.output)
        self.assertIn("Random user-agent requested", logTextStr)
        self.assertIn("Chrome user-agent pool generated", logTextStr)
        self.assertIn("Last random Chrome user-agent Keyval save attempted", logTextStr)

    def testEachBatchValueIsLoggedWhenDebugLoggingIsOn(self) -> None:
        service = self.buildService()

        with self.assertLogs(CORE_LOGGER_NAME_STR, level="DEBUG") as logContext:
            service.random(resultCount=3)

        self.assertEqual(
            3, sum("Random user-agent selected" in lineStr for lineStr in logContext.output)
        )

    def testBatchValuesAreNotLoggedWhenDebugLoggingIsOff(self) -> None:
        service = self.buildService()

        with patch(
            "n_user_agent.core.service.chrome_user_agent_pool_service.logger"
        ) as loggerMock:
            loggerMock.isEnabledFor.return_value = False
            self.assertEqual(3, len(service.random(resultCount=3)))

        # Asked once for the whole batch, not once for each value.
        loggerMock.isEnabledFor.assert_called_once_with(logging.DEBUG)
        self.assertNotIn(
            "Random user-agent selected",
            " ".join(str(callObject.args[0]) for callObject in loggerMock.debug.call_args_list),
        )

    def testInfoLogsShowTimingAndKeyValUrl(self) -> None:
        service = self.buildService()

        with self.assertLogs(CORE_LOGGER_NAME_STR, level="INFO") as logContext:
            service.random()

        logTextStr = "\n".join(logContext.output)
        self.assertIn("Last random Chrome user-agent Keyval location", logTextStr)
        self.assertIn("https://api.keyval.org/get/fake-", logTextStr)
        self.assertIn("operation=random", logTextStr)
        self.assertRegex(logTextStr, r"Total run time: \d+\.\d{2} seconds operation=random")



class ChromeUserAgentPoolCacheFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporaryDirectory.cleanup)
        self.cacheFilePath = Path(self.temporaryDirectory.name) / "pool.json"

    def buildService(self, shouldRaiseBool=False):
        environmentDict = {"USER_AGENT_POOL_CACHE_FILE": str(self.cacheFilePath)}
        with patch.dict(os.environ, environmentDict):
            return ChromeUserAgentPoolService(
                chromeForTestingVersionProxy=FakeChromeForTestingVersionProxy(
                    versionList=["150.0.7871.46"],
                    channelVersionMap={"Stable": "150.0.7871.46"},
                    shouldRaiseBool=shouldRaiseBool,
                ),
                keyValStoreProxy=FakeKeyValStoreProxy(),
                randomGenerator=random.Random(7),
            )

    def testNewServiceFallsBackToPoolSavedByEarlierService(self) -> None:
        firstUserAgentStr = self.buildService().random(channelStr="Stable")
        self.assertIn("Chrome/150.0.7871.46", self.buildService().latest())
        self.assertTrue(self.cacheFilePath.exists())

        offlineService = self.buildService(shouldRaiseBool=True)
        self.assertIn("Chrome/150.0.7871.46", offlineService.random(channelStr="Stable"))
        self.assertIn("Chrome/150.0.7871.46", offlineService.latest())
        self.assertIn("Chrome/150.0.7871.46", firstUserAgentStr)

    def testOfflineServiceWithoutSavedPoolStillRaises(self) -> None:
        with self.assertRaises(ChromeUserAgentPoolUnavailableError):
            self.buildService(shouldRaiseBool=True).random(channelStr="Stable")

    def testCacheFileEnvironmentChoosesThePath(self) -> None:
        with patch.dict(os.environ, {"USER_AGENT_POOL_CACHE_FILE": str(self.cacheFilePath)}):
            service = ChromeUserAgentPoolService(keyValStoreProxy=FakeKeyValStoreProxy())
        self.assertEqual(self.cacheFilePath, service.chromeUserAgentPoolRepo.cacheFilePath)

    def testMemoryBackendKeepsThePoolOffDisk(self) -> None:
        environmentDict = {
            "USER_AGENT_POOL_CACHE_BACKEND": "memory",
            "USER_AGENT_POOL_CACHE_FILE": str(self.cacheFilePath),
        }
        with patch.dict(os.environ, environmentDict):
            service = ChromeUserAgentPoolService(keyValStoreProxy=FakeKeyValStoreProxy())
        self.assertIsNone(service.chromeUserAgentPoolRepo.cacheFilePath)

    def testUnsetEnvironmentUsesTheUserCacheDirectory(self) -> None:
        environmentDict = {"USER_AGENT_POOL_CACHE_BACKEND": "", "USER_AGENT_POOL_CACHE_FILE": ""}
        homePath = Path(self.temporaryDirectory.name)
        with patch.dict(os.environ, environmentDict), patch(
            "n_user_agent.core.helper.user_cache_directory_helper.Path.home", return_value=homePath
        ):
            cacheFilePath = ChromeUserAgentPoolService(
                keyValStoreProxy=FakeKeyValStoreProxy(),
                chromeUserAgentPoolRepo=ChromeUserAgentPoolRepo(),
            ).resolveChromeUserAgentPoolCacheFilePath()
        self.assertEqual("chrome_user_agent_pool_cache.json", cacheFilePath.name)
        self.assertEqual("n-user-agent", cacheFilePath.parent.name)
        if sys.platform == "darwin":
            self.assertEqual(homePath / "Library" / "Caches" / "n-user-agent", cacheFilePath.parent)


if __name__ == "__main__":
    unittest.main()
