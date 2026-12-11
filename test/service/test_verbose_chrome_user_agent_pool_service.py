import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from n_user_agent.core.service.verbose_chrome_user_agent_pool_service import (
    VerboseChromeUserAgentPoolService,
)


class FakeChromeUserAgentPoolRepo:
    def __init__(self, userAgentList=None) -> None:
        self.userAgentList = list(userAgentList or [])

    def getUserAgentList(self):
        return list(self.userAgentList)


class FakeChromeUserAgentPoolService:
    def __init__(self) -> None:
        self.cachedUserAgentList = [
            (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/150.0.7871.46 Safari/537.36"
            )
        ]
        self.selectedUserAgentStr = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/151.0.7922.10 Safari/537.36"
        )
        self.chromeUserAgentPoolRepo = FakeChromeUserAgentPoolRepo(
            [
                self.selectedUserAgentStr,
                self.cachedUserAgentList[0],
            ]
        )
        self.randomCallDict = None
        self.candidateCallDict = None

    def getCachedUserAgents(self):
        return list(self.cachedUserAgentList)

    def random(
        self,
        channelStr=None,
        count=None,
        platformFamilyList=None,
        releaseChannelList=None,
    ):
        self.randomCallDict = {
            "channelStr": channelStr,
            "count": count,
            "platformFamilyList": platformFamilyList,
            "releaseChannelList": releaseChannelList,
        }
        return self.selectedUserAgentStr

    def getRandomCandidateUserAgentList(
        self,
        releaseChannelList=None,
        count=None,
        platformFamilyList=None,
    ):
        self.candidateCallDict = {
            "releaseChannelList": releaseChannelList,
            "count": count,
            "platformFamilyList": platformFamilyList,
        }
        return [
            self.selectedUserAgentStr,
            self.cachedUserAgentList[0],
        ]


class VerboseChromeUserAgentPoolServiceTest(unittest.TestCase):
    def testDefaultOutputUsesForgeFormatIncludingCacheMessages(self) -> None:
        scriptStr = """
from test.service.test_verbose_chrome_user_agent_pool_service import FakeChromeUserAgentPoolService
from n_user_agent.core.service.verbose_chrome_user_agent_pool_service import VerboseChromeUserAgentPoolService
from n_log_forge import flush
VerboseChromeUserAgentPoolService(
    chromeUserAgentPoolService=FakeChromeUserAgentPoolService(),
).run()
assert flush()
"""
        for debuggingStr in ("false", "true"):
            with self.subTest(debugging=debuggingStr):
                result = subprocess.run(
                    [sys.executable, "-c", scriptStr],
                    cwd=Path(__file__).resolve().parents[2],
                    env={**os.environ, "DEBUGGING": debuggingStr, "LOGGER": "INFO"},
                    capture_output=True,
                    text=True,
                    check=True,
                )
                lineList = (result.stdout + result.stderr).splitlines()
                self.assertEqual(8, len(lineList))
                for lineStr in lineList:
                    self.assertRegex(
                        lineStr,
                        r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}Z"
                        r" \| INFO\s+\| N User Agent\s+\| .* \| "
                        r"n-user-agent\.core\.service\.verbose_chrome_user_agent_pool_service \| ",
                    )
                self.assertIn("[cache] checking saved user-agent list", lineList[4])

    def testFailedRunReportsTotalTimeOnceAndPreservesError(self) -> None:
        fakeService = FakeChromeUserAgentPoolService()
        outputList = []
        clockList = [10.0, 12.345]
        service = VerboseChromeUserAgentPoolService(
            chromeUserAgentPoolService=fakeService,
            outputFunc=outputList.append,
            perfCounterFunc=lambda: clockList.pop(0),
        )
        with patch.dict(os.environ, {"LOGGER": "INFO", "DEBUGGING": ""}), patch.object(
            fakeService, "random", side_effect=RuntimeError("offline failure")
        ):
            with self.assertRaisesRegex(RuntimeError, "offline failure"):
                service.run()
        self.assertEqual(sum("Total run time:" in line for line in outputList), 1)
        self.assertTrue(outputList[-1].endswith("Total run time: 2.35 seconds operation=run"))

    def testRunSetsFinalValueAndRankedUserAgentList(self) -> None:
        previousLoggerStr = os.environ.get("LOGGER")
        previousDebuggingStr = os.environ.pop("DEBUGGING", None)
        previousKeyValBaseUrlStr = os.environ.get("KEY_VAL_BASE_URL")
        previousNamespaceStr = os.environ.get("USER_AGENT_POOL_NAMESPACE")
        os.environ["LOGGER"] = "INFO"
        os.environ.pop("KEY_VAL_BASE_URL", None)
        os.environ.pop("USER_AGENT_POOL_NAMESPACE", None)
        outputList = []
        clockList = [10.0, 19.064]

        try:
            service = VerboseChromeUserAgentPoolService(
                chromeUserAgentPoolService=FakeChromeUserAgentPoolService(),
                outputFunc=outputList.append,
                perfCounterFunc=lambda: clockList.pop(0),
            )
            resultStr = service.run()
        finally:
            if previousLoggerStr is None:
                os.environ.pop("LOGGER", None)
            else:
                os.environ["LOGGER"] = previousLoggerStr
            if previousDebuggingStr is not None:
                os.environ["DEBUGGING"] = previousDebuggingStr
            if previousKeyValBaseUrlStr is None:
                os.environ.pop("KEY_VAL_BASE_URL", None)
            else:
                os.environ["KEY_VAL_BASE_URL"] = previousKeyValBaseUrlStr
            if previousNamespaceStr is None:
                os.environ.pop("USER_AGENT_POOL_NAMESPACE", None)
            else:
                os.environ["USER_AGENT_POOL_NAMESPACE"] = previousNamespaceStr

        self.assertEqual(service.finalValueStr, resultStr)
        self.assertIn("Chrome/151.0.7922.10", service.finalValueStr)
        self.assertEqual(2, len(service.rankedUserAgentList))
        self.assertTrue(all(" | INFO | " not in lineStr for lineStr in outputList))
        self.assertEqual("=== User-agent pool discovery run ===", outputList[0])
        self.assertRegex(outputList[1], r"^\[run\] hashed storage key: [a-f0-9]{64}$")
        self.assertEqual("[run] log level: INFO", outputList[2])
        self.assertEqual(
            "[run] note: KeyVal persistence is off unless KEY_VAL_BASE_URL is set",
            outputList[3],
        )
        self.assertEqual("[cache] checking saved user-agent list", outputList[4])
        self.assertIn("[cache] usable saved user-agent:", outputList[5])
        self.assertIn("[run] selected user-agent:", outputList[6])
        self.assertEqual("Total run time: 9.06 seconds operation=run", outputList[7])

    def testGetLoggerLevelNameUsesDebuggingPrecedence(self) -> None:
        previousLoggerStr = os.environ.get("LOGGER")
        previousDebuggingStr = os.environ.get("DEBUGGING")
        service = VerboseChromeUserAgentPoolService(
            chromeUserAgentPoolService=FakeChromeUserAgentPoolService(),
        )

        try:
            os.environ["LOGGER"] = "INFO"
            os.environ["DEBUGGING"] = "true"
            self.assertEqual("DEBUG", service.getLoggerLevelName())

            os.environ["LOGGER"] = "DEBUG"
            os.environ["DEBUGGING"] = "false"
            self.assertEqual("INFO", service.getLoggerLevelName())

            os.environ.pop("DEBUGGING")
            os.environ["LOGGER"] = "warm"
            self.assertEqual("WARNING", service.getLoggerLevelName())

            os.environ["LOGGER"] = "critical"
            self.assertEqual("CRITICAL", service.getLoggerLevelName())

            os.environ["LOGGER"] = "40"
            self.assertEqual("ERROR", service.getLoggerLevelName())
        finally:
            if previousLoggerStr is None:
                os.environ.pop("LOGGER", None)
            else:
                os.environ["LOGGER"] = previousLoggerStr
            if previousDebuggingStr is None:
                os.environ.pop("DEBUGGING", None)
            else:
                os.environ["DEBUGGING"] = previousDebuggingStr

    def testRunAcceptsRandomOptionParameters(self) -> None:
        outputList = []
        fakePoolService = FakeChromeUserAgentPoolService()
        clockList = [10.0, 10.5]
        service = VerboseChromeUserAgentPoolService(
            chromeUserAgentPoolService=fakePoolService,
            outputFunc=outputList.append,
            perfCounterFunc=lambda: clockList.pop(0),
        )

        resultStr = service.run(
            releaseChannelList=["Stable", "Canary"],
            count=2,
            platformFamilyList=["Linux"],
            rankedCount=2,
        )

        self.assertEqual(fakePoolService.selectedUserAgentStr, resultStr)
        self.assertEqual(
            {
                "channelStr": None,
                "count": 2,
                "platformFamilyList": ["Linux"],
                "releaseChannelList": ["Stable", "Canary"],
            },
            fakePoolService.randomCallDict,
        )
        self.assertEqual(
            {
                "releaseChannelList": ["Stable", "Canary"],
                "count": 2,
                "platformFamilyList": ["Linux"],
            },
            fakePoolService.candidateCallDict,
        )
        self.assertEqual(2, len(service.rankedUserAgentList))
        self.assertIn(
            "[run] options: releaseChannels=Stable|Canary, count=2, platformFamilies=Linux, rankedCount=2",
            outputList,
        )


if __name__ == "__main__":
    unittest.main()
