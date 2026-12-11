import shutil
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
            sourcePath = tempPath / "source"
            sourcePath.mkdir()
            shutil.copytree(repoPath / "n_user_agent", sourcePath / "n_user_agent")
            for fileName in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copy2(repoPath / fileName, sourcePath / fileName)
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    str(sourcePath),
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
                topLevelFileName = next(
                    fileName
                    for fileName in wheelFile.namelist()
                    if fileName.endswith(".dist-info/top_level.txt")
                )
                topLevelTextStr = wheelFile.read(topLevelFileName).decode("utf-8").strip()
                topLevelNameSet = set(topLevelTextStr.splitlines())
                self.assertEqual({"n_user_agent"}, topLevelNameSet)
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
