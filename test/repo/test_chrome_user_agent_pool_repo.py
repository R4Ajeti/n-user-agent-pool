import unittest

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


if __name__ == "__main__":
    unittest.main()
