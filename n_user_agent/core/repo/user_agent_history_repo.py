from __future__ import annotations

from collections import deque
from collections.abc import Mapping

from n_user_agent.core.constant.chrome_user_agent_pool_constant import MAX_RECORD_COUNT_INT


class UserAgentHistoryRepo:
    def __init__(self) -> None:
        self._historyRecordDeque: deque[dict[str, object]] = deque(maxlen=MAX_RECORD_COUNT_INT)

    def appendHistoryRecord(self, historyRecordDict: Mapping[str, object]) -> None:
        self._historyRecordDeque.append(dict(historyRecordDict))

    def getHistoryRecordList(self, count: int | None = None) -> list[dict[str, object]]:
        historyRecordList = list(self._historyRecordDeque)
        if count is not None:
            historyRecordList = historyRecordList[-count:] if count > 0 else []

        return [dict(historyRecordDict) for historyRecordDict in historyRecordList]
