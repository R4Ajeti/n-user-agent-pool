import unittest
from unittest.mock import patch

from n_user_agent.core.repo.user_agent_history_repo import UserAgentHistoryRepo


class UserAgentHistoryRepoTest(unittest.TestCase):
    def testAppendAndReadHistoryRecords(self) -> None:
        repo = UserAgentHistoryRepo()
        repo.appendHistoryRecord({"userAgent": "first"})
        repo.appendHistoryRecord({"userAgent": "second"})

        self.assertEqual(
            [{"userAgent": "first"}, {"userAgent": "second"}],
            repo.getHistoryRecordList(),
        )
        self.assertEqual(
            [{"userAgent": "second"}],
            repo.getHistoryRecordList(1),
        )

    @patch("n_user_agent.core.repo.user_agent_history_repo.MAX_RECORD_COUNT_INT", 3)
    def testRepoKeepsOnlyTheNewestRecords(self) -> None:
        repo = UserAgentHistoryRepo()
        for indexInt in range(5):
            repo.appendHistoryRecord({"userAgent": indexInt})
        self.assertEqual([2, 3, 4], [record["userAgent"] for record in repo.getHistoryRecordList()])
        for count, expectedList in ((2, [3, 4]), (3, [2, 3, 4]), (99, [2, 3, 4]), (0, []), (-1, [])):
            with self.subTest(count=count):
                self.assertEqual(
                    expectedList,
                    [record["userAgent"] for record in repo.getHistoryRecordList(count)],
                )

    def testReturnedRecordsAreCopies(self) -> None:
        repo = UserAgentHistoryRepo()
        recordDict = {"userAgent": "first"}
        repo.appendHistoryRecord(recordDict)
        recordDict["userAgent"] = "changed"
        repo.getHistoryRecordList()[0]["userAgent"] = "changed"
        repo.getHistoryRecordList(1)[0]["userAgent"] = "changed"
        self.assertEqual([{"userAgent": "first"}], repo.getHistoryRecordList())


if __name__ == "__main__":
    unittest.main()
