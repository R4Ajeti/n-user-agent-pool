import unittest

from n_user_agent.core.helper.dotted_version_format_helper import (
    getDottedVersionSortKey,
    isValidDottedVersion,
    sortDottedVersionList,
)


class DottedVersionFormatHelperTest(unittest.TestCase):
    def testValidDottedVersionRequiresChromeLikeParts(self) -> None:
        self.assertTrue(isValidDottedVersion("150.0.7871.46"))
        self.assertTrue(isValidDottedVersion("150.0.7871"))
        self.assertFalse(isValidDottedVersion("150"))
        self.assertFalse(isValidDottedVersion("latest"))
        self.assertFalse(isValidDottedVersion(""))
        self.assertFalse(isValidDottedVersion(None))
        self.assertFalse(isValidDottedVersion("\u0661\u0665\u0660.0.7871.46"))

    def testSortDottedVersionListUsesNumericOrder(self) -> None:
        resultList = sortDottedVersionList(
            ["99.0.1.1", "150.0.7871.46", "149.0.8000.1"]
        )
        self.assertEqual(["150.0.7871.46", "149.0.8000.1", "99.0.1.1"], resultList)

    def testSortDottedVersionListCleansInputAndPadsMissingPatch(self) -> None:
        self.assertEqual(
            ["150.0.7871", "150.0.7871.1", "150.0.7872"],
            sortDottedVersionList(
                ["150.0.7872", " 150.0.7871.1 ", "150.0.7871", "150.0.7871.1", "latest", None, 7],
                reverseBool=False,
            ),
        )

    def testGetDottedVersionSortKeyRejectsInvalidVersion(self) -> None:
        with self.assertRaises(ValueError):
            getDottedVersionSortKey("not-a-version")


if __name__ == "__main__":
    unittest.main()
