from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable, Iterator
from typing import Any, TypeVar


ValueType = TypeVar("ValueType")


def iterateShuffledByGroup(
    valueList: Iterable[ValueType],
    getGroupFunc: Callable[[ValueType], Hashable],
    randomGenerator: Any,
) -> Iterator[ValueType]:
    """Yield every value once in random order, one from each group before a second from any."""
    remainingMap: dict[Hashable, list[ValueType]] = defaultdict(list)
    for value in valueList:
        remainingMap[getGroupFunc(value)].append(value)

    while remainingMap:
        roundGroupList = list(remainingMap)
        while roundGroupList:
            group = randomGenerator.choice(roundGroupList)
            roundGroupList.remove(group)
            value = randomGenerator.choice(remainingMap[group])
            remainingMap[group].remove(value)
            if not remainingMap[group]:
                del remainingMap[group]
            yield value


def chooseLeastUsed(
    valueList: Iterable[ValueType],
    useCounter: Counter[ValueType],
    randomGenerator: Any,
) -> ValueType:
    """Choose at random among the values used least so far, and count this use."""
    candidateList = list(valueList)
    leastUseInt = min(useCounter[value] for value in candidateList)
    selectedValue = randomGenerator.choice(
        [value for value in candidateList if useCounter[value] == leastUseInt]
    )
    useCounter[selectedValue] += 1
    return selectedValue
