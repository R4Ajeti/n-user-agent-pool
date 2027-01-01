import json
import os
import random
import sys
import tempfile
import unittest
import io
import logging
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    CORE_LOGGER_NAME_STR,
    KEY_VAL_LAST_RANDOM_USER_AGENT_KEY_STR,
    TIMING_DURATION_MILLISECOND_JSON_KEY_STR,
    TIMING_DURATION_SECOND_JSON_KEY_STR,
    TIMING_ERROR_TYPE_JSON_KEY_STR,
    TIMING_OPERATION_JSON_KEY_STR,
    TIMING_RESULT_JSON_KEY_STR,
    TIMING_SUCCESS_BOOL_JSON_KEY_STR,
    TIMING_TIMING_JSON_KEY_STR,
    USER_AGENT_HISTORY_BACKEND_ENV_STR,
    USER_AGENT_HISTORY_FIREBASE_REALTIME_DATABASE_BACKEND_STR,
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
