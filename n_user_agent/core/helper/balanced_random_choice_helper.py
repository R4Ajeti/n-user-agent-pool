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
            group = _chooseOne(roundGroupList, randomGenerator)
            roundGroupList.remove(group)
            groupValueList = remainingMap[group]
            value = _chooseOne(groupValueList, randomGenerator)
            groupValueList.remove(value)
            if not groupValueList:
                del remainingMap[group]
            yield value


def chooseLeastUsed(
    valueList: Iterable[ValueType],
    useCounter: Counter[ValueType],
    randomGenerator: Any,
) -> ValueType:
    """Choose at random among the values used least so far, and count this use."""
    candidateList = list(valueList)
    useCountList = [useCounter[value] for value in candidateList]
    leastUseInt = min(useCountList)
    selectedValue = _chooseOne(
        [value for value, useInt in zip(candidateList, useCountList) if useInt == leastUseInt],
        randomGenerator,
    )
    useCounter[selectedValue] += 1
    return selectedValue


def _chooseOne(valueList: list[ValueType], randomGenerator: Any) -> ValueType:
    """Choose a value at random; a generator may be slow, so it is not asked about one value."""
    return valueList[0] if len(valueList) == 1 else randomGenerator.choice(valueList)
