import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from n_user_agent import ChromeUserAgentPoolService


class PackageImportTest(unittest.TestCase):
    def testSourceNamespaceImportsService(self) -> None:
        self.assertEqual(
            "ChromeUserAgentPoolService",
            ChromeUserAgentPoolService.__name__,
        )

    def testWheelExportsUserAgentNamespaceOnly(self) -> None:
        repoPath = Path(__file__).resolve().parents[1]
        nLogForgeRepoPath = repoPath.parent / "n-log-forge"
        with tempfile.TemporaryDirectory() as tempDirStr:
            tempPath = Path(tempDirStr)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    str(repoPath),
                    "-w",
                    str(tempPath),
                    "--no-deps",
                    "--no-build-isolation",
                ],
                check=True,
                cwd=tempPath,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            wheelPath = next(tempPath.glob("*.whl"))

            with zipfile.ZipFile(wheelPath) as wheelFile:
                packageRoots = {
                    name.partition("/")[0] for name in wheelFile.namelist()
                    if ".dist-info/" not in name
                }
                self.assertEqual({"n_user_agent"}, packageRoots)
                self.assertIn(
                    "n_user_agent/core/service/chrome_user_agent_pool_service.py",
                    wheelFile.namelist(),
                )

            importResult = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import sys; "
                        f"sys.path.insert(0, {str(nLogForgeRepoPath)!r}); "
                        f"sys.path.insert(0, {str(wheelPath)!r}); "
                        "from n_user_agent import ChromeUserAgentPoolService; "
                        "print(ChromeUserAgentPoolService.__name__)"
                    ),
                ],
                check=True,
                cwd=tempPath,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual("ChromeUserAgentPoolService", importResult.stdout.strip())


if __name__ == "__main__":
    unittest.main()
