import json
import unittest

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST,
)
from n_user_agent.core.helper.user_agent_format_helper import (
    buildChromeUserAgent,
    extractChromeVersionFromUserAgent,
    getDesktopPlatformFamily,
    isValidChromeUserAgent,
    parseChromeUserAgent,
)


class UserAgentFormatHelperTest(unittest.TestCase):
    def testBuildChromeUserAgentCreatesValidChromeString(self) -> None:
        userAgentStr = buildChromeUserAgent(
            "150.0.7871.46",
            "Windows NT 10.0; Win64; x64",
        )
        self.assertTrue(isValidChromeUserAgent(userAgentStr))
        self.assertIn("Chrome/150.0.7871.46", userAgentStr)

    def testBuildChromeUserAgentRejectsInvalidVersion(self) -> None:
        with self.assertRaises(ValueError):
            buildChromeUserAgent("latest", "X11; Linux x86_64")

    def testEverySupportedPlatformMakesAValidUserAgent(self) -> None:
        for platformFragmentStr in SUPPORTED_DESKTOP_PLATFORM_FRAGMENT_LIST:
            with self.subTest(platformFragment=platformFragmentStr):
                userAgentStr = buildChromeUserAgent("150.0.7871.46", platformFragmentStr)
                self.assertTrue(isValidChromeUserAgent(userAgentStr))
                self.assertEqual(
                    (platformFragmentStr, "150.0.7871.46"), parseChromeUserAgent(userAgentStr)
                )
                self.assertIsNone(parseChromeUserAgent(f"{userAgentStr}\n"))

    def testValuesTheTemplateCannotProduceAreInvalid(self) -> None:
        validUserAgentStr = buildChromeUserAgent("150.0.7871.46", "X11; Linux x86_64")
        for invalidValue in (
            validUserAgentStr.replace(" AppleWebKit", "\r\nX-Extra: 1 AppleWebKit"),
            validUserAgentStr.replace("X11;", "X11;\n"),
            validUserAgentStr.replace("X11;", "X11; \u00e9"),
            json.dumps({"userAgent": validUserAgentStr}),
            f"{validUserAgentStr}\n",
            f"{validUserAgentStr} Edg/150.0.0.0",
            validUserAgentStr.replace("X11; Linux x86_64", ""),
            validUserAgentStr.replace("150.0.7871.46", "latest"),
            validUserAgentStr.replace("150.0.7871.46", "150.0.7871." + "9" * 11),
            None,
        ):
            with self.subTest(invalidValue=invalidValue):
                self.assertFalse(isValidChromeUserAgent(invalidValue))

    def testExtractChromeVersionFromUserAgent(self) -> None:
        userAgentStr = buildChromeUserAgent(
            "151.0.7922.10",
            "Macintosh; Intel Mac OS X 14_7_1",
        )
        self.assertEqual("151.0.7922.10", extractChromeVersionFromUserAgent(userAgentStr))

    def testGetDesktopPlatformFamily(self) -> None:
        self.assertEqual(
            "Windows",
            getDesktopPlatformFamily(
                buildChromeUserAgent("150.0.7871.46", "Windows NT 10.0; Win64; x64")
            ),
        )
        self.assertEqual(
            "macOS",
            getDesktopPlatformFamily(
                buildChromeUserAgent(
                    "150.0.7871.46",
                    "Macintosh; Intel Mac OS X 10_15_7",
                )
            ),
        )
        self.assertEqual(
            "Linux",
            getDesktopPlatformFamily(
                buildChromeUserAgent("150.0.7871.46", "X11; Linux x86_64")
            ),
        )


if __name__ == "__main__":
    unittest.main()
