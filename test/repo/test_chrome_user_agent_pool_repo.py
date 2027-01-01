import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from n_user_agent.core.repo.chrome_user_agent_pool_repo import ChromeUserAgentPoolRepo


class ChromeUserAgentPoolRepoTest(unittest.TestCase):
    def testRepoStoresUserAgentListCopy(self) -> None:
        repo = ChromeUserAgentPoolRepo()
        originalList = ["ua-1"]
        repo.saveUserAgentList(originalList)
        originalList.append("ua-2")
        self.assertEqual(["ua-1"], repo.getUserAgentList())

    def testRepoStoresLastRandomUserAgent(self) -> None:
        repo = ChromeUserAgentPoolRepo()
        repo.saveLastRandomUserAgent("ua")
        self.assertEqual("ua", repo.getLastRandomUserAgent())

    def testRepoStoresChannelVersionMapCopy(self) -> None:
        repo = ChromeUserAgentPoolRepo()
        versionMap = {"Stable": "150.0.7871.46"}
        repo.saveChannelVersionMap(versionMap)
        versionMap["Stable"] = "1.0.0.0"
        self.assertEqual({"Stable": "150.0.7871.46"}, repo.getChannelVersionMap())

    def testRepoStoresCallTimingCopy(self) -> None:
        repo = ChromeUserAgentPoolRepo()
        timingDict = {"operation": "latest", "durationSecond": 0.001}
        repo.saveCallTiming(timingDict)
        timingDict["operation"] = "random"

        self.assertEqual("latest", repo.getLastCallTiming()["operation"])
        self.assertEqual("latest", repo.getCallTimingList()[0]["operation"])

    @patch("n_user_agent.core.repo.chrome_user_agent_pool_repo.MAX_RECORD_COUNT_INT", 3)
    def testRepoKeepsOnlyTheNewestCallTimings(self) -> None:
        repo = ChromeUserAgentPoolRepo()
        for indexInt in range(5):
            repo.saveCallTiming({"operation": indexInt})
        self.assertEqual([2, 3, 4], [timing["operation"] for timing in repo.getCallTimingList()])

    def testRepoWithoutCacheFileWritesNothing(self) -> None:
        repo = ChromeUserAgentPoolRepo()
        repo.saveUserAgentList(["ua-1"])
        self.assertIsNone(repo.cacheFilePath)


class ChromeUserAgentPoolRepoCacheFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporaryDirectory.cleanup)
        self.cacheFilePath = Path(self.temporaryDirectory.name) / "nested" / "pool.json"

    def testNewRepoLoadsValuesSavedByAnotherRepo(self) -> None:
        firstRepo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        firstRepo.saveUserAgentList(["ua-1", "ua-2"])
        firstRepo.saveChannelVersionMap({"Stable": "150.0.7871.46"})
        firstRepo.saveLastRandomUserAgent("ua-1")

        secondRepo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        self.assertEqual(["ua-1", "ua-2"], secondRepo.getUserAgentList())
        self.assertEqual({"Stable": "150.0.7871.46"}, secondRepo.getChannelVersionMap())
        self.assertIsNone(secondRepo.getLastRandomUserAgent())

    def testSaveKeepsTheValueAnotherRepoSaved(self) -> None:
        ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath).saveChannelVersionMap({"Beta": "151.0.1.2"})
        staleRepo = ChromeUserAgentPoolRepo(cacheFilePath=Path(self.temporaryDirectory.name) / "absent.json")
        staleRepo._cacheFilePath = self.cacheFilePath
        staleRepo.saveUserAgentList(["ua-1"])

        cacheDict = json.loads(self.cacheFilePath.read_text(encoding="utf-8"))
        self.assertEqual({"Beta": "151.0.1.2"}, cacheDict["channelVersionMap"])
        self.assertEqual(["ua-1"], cacheDict["userAgentList"])

    def testUnchangedValueDoesNotRewriteTheFile(self) -> None:
        repo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        repo.saveUserAgentList(["ua-1"])
        with patch("n_user_agent.core.repo.chrome_user_agent_pool_repo.os.replace") as replaceMock:
            repo.saveUserAgentList(["ua-1"])
        replaceMock.assert_not_called()

        # A file deleted in the meantime is written again, even for the same value.
        self.cacheFilePath.unlink()
        repo.saveUserAgentList(["ua-1"])
        cacheDict = json.loads(self.cacheFilePath.read_text(encoding="utf-8"))
        self.assertEqual(["ua-1"], cacheDict["userAgentList"])

    def testUnchangedFileIsNotReadAgain(self) -> None:
        repo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        repo.saveUserAgentList(["ua-1"])
        with patch(
            "n_user_agent.core.repo.chrome_user_agent_pool_repo.json.loads", wraps=json.loads
        ) as loadsMock:
            repo.saveUserAgentList(["ua-1"])
            repo.saveChannelVersionMap({"Stable": "150.0.7871.46"})
            repo.saveChannelVersionMap({"Stable": "150.0.7871.46"})
        loadsMock.assert_not_called()
        cacheDict = json.loads(self.cacheFilePath.read_text(encoding="utf-8"))
        self.assertEqual(
            {"userAgentList": ["ua-1"], "channelVersionMap": {"Stable": "150.0.7871.46"}},
            cacheDict,
        )

    def testFileChangedByAnotherRepoIsReadAgain(self) -> None:
        repo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        repo.saveUserAgentList(["ua-1"])
        otherRepo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        otherRepo.saveChannelVersionMap({"Beta": "151.0.1.2"})
        otherRepo.saveUserAgentList(["ua-9"])

        # The other repo's map stays, and the list it replaced is written again.
        repo.saveUserAgentList(["ua-1"])
        cacheDict = json.loads(self.cacheFilePath.read_text(encoding="utf-8"))
        self.assertEqual(
            {"userAgentList": ["ua-1"], "channelVersionMap": {"Beta": "151.0.1.2"}}, cacheDict
        )

    def testSaveThatFailedIsTriedAgain(self) -> None:
        repo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
        repo.saveUserAgentList(["ua-1"])
        with patch(
            "n_user_agent.core.repo.chrome_user_agent_pool_repo.os.replace", side_effect=OSError
        ):
            repo.saveUserAgentList(["ua-2"])
        self.assertEqual(["ua-2"], repo.getUserAgentList())
        self.assertEqual(["pool.json"], [path.name for path in self.cacheFilePath.parent.iterdir()])

        repo.saveUserAgentList(["ua-2"])
        cacheDict = json.loads(self.cacheFilePath.read_text(encoding="utf-8"))
        self.assertEqual(["ua-2"], cacheDict["userAgentList"])

    def testUnreadableOrWrongShapedFileIsIgnored(self) -> None:
        self.cacheFilePath.parent.mkdir(parents=True)
        for contentStr in ["{not json", "[1, 2]", '{"userAgentList": "ua", "channelVersionMap": [1]}']:
            self.cacheFilePath.write_text(contentStr, encoding="utf-8")
            repo = ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath)
            self.assertEqual([], repo.getUserAgentList())
            self.assertEqual({}, repo.getChannelVersionMap())

        self.cacheFilePath.write_text('{"userAgentList": ["ua-1", 7]}', encoding="utf-8")
        self.assertEqual(["ua-1"], ChromeUserAgentPoolRepo(cacheFilePath=self.cacheFilePath).getUserAgentList())

    def testUnwritableLocationKeepsValuesInMemory(self) -> None:
        blockingFilePath = Path(self.temporaryDirectory.name) / "blocking"
        blockingFilePath.write_text("", encoding="utf-8")
        repo = ChromeUserAgentPoolRepo(cacheFilePath=blockingFilePath / "pool.json")
        repo.saveUserAgentList(["ua-1"])
        self.assertEqual(["ua-1"], repo.getUserAgentList())
        self.assertEqual(["blocking"], [path.name for path in Path(self.temporaryDirectory.name).iterdir()])


if __name__ == "__main__":
    unittest.main()
