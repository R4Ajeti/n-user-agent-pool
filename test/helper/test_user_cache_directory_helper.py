import unittest
from pathlib import Path

from n_user_agent.core.helper.user_cache_directory_helper import getUserCacheDirectoryPath


class UserCacheDirectoryHelperTest(unittest.TestCase):
    homePath = Path("/home/example")

    def testMacOsUsesLibraryCaches(self) -> None:
        self.assertEqual(
            self.homePath / "Library" / "Caches" / "app",
            getUserCacheDirectoryPath("app", "darwin", {}, self.homePath),
        )

    def testLinuxUsesXdgCacheHomeOrDotCache(self) -> None:
        self.assertEqual(
            Path("/xdg/cache") / "app",
            getUserCacheDirectoryPath("app", "linux", {"XDG_CACHE_HOME": "/xdg/cache"}, self.homePath),
        )
        self.assertEqual(
            self.homePath / ".cache" / "app",
            getUserCacheDirectoryPath("app", "linux", {"XDG_CACHE_HOME": " "}, self.homePath),
        )

    def testWindowsUsesLocalAppData(self) -> None:
        self.assertEqual(
            Path("C:/Users/example/AppData/Local") / "app",
            getUserCacheDirectoryPath(
                "app", "win32", {"LOCALAPPDATA": "C:/Users/example/AppData/Local"}, self.homePath
            ),
        )
        self.assertEqual(
            self.homePath / "AppData" / "Local" / "app",
            getUserCacheDirectoryPath("app", "win32", {}, self.homePath),
        )


if __name__ == "__main__":
    unittest.main()
