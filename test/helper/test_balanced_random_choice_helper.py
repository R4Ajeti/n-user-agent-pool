import random
import unittest
from collections import Counter

from n_user_agent.core.helper.balanced_random_choice_helper import (
    chooseLeastUsed,
    iterateShuffledByGroup,
)


VALUE_LIST = ["a1", "a2", "a3", "b1", "c1", "c2"]


def shuffleByFirstLetter(seedInt: int) -> list[str]:
    return list(
        iterateShuffledByGroup(VALUE_LIST, lambda valueStr: valueStr[0], random.Random(seedInt))
    )


class BalancedRandomChoiceHelperTest(unittest.TestCase):
    def testEveryValueComesOnceAndGroupsTakeTurns(self) -> None:
        for seedInt in range(20):
            with self.subTest(seed=seedInt):
                resultList = shuffleByFirstLetter(seedInt)
                self.assertEqual(VALUE_LIST, sorted(resultList))
                self.assertEqual({"a", "b", "c"}, {valueStr[0] for valueStr in resultList[:3]})
                self.assertEqual({"a", "c"}, {valueStr[0] for valueStr in resultList[3:5]})

    def testEveryValueCanComeFirstAndASeedRepeatsTheOrder(self) -> None:
        self.assertEqual(
            set(VALUE_LIST), {shuffleByFirstLetter(seedInt)[0] for seedInt in range(200)}
        )
        self.assertEqual(shuffleByFirstLetter(1), shuffleByFirstLetter(1))

    def testNoValueYieldsNothing(self) -> None:
        self.assertEqual([], list(iterateShuffledByGroup([], str, random.Random(1))))

    def testLeastUsedValuesAreChosenBeforeOthersAndCounted(self) -> None:
        for seedInt in range(20):
            with self.subTest(seed=seedInt):
                randomGenerator = random.Random(seedInt)
                useCounter = Counter({"a": 2})
                resultList = [
                    chooseLeastUsed(["a", "b", "c"], useCounter, randomGenerator) for _ in range(7)
                ]
                self.assertEqual({"b", "c"}, set(resultList[:2]))
                self.assertEqual({"b", "c"}, set(resultList[2:4]))
                self.assertEqual({"a", "b", "c"}, set(resultList[4:]))
                self.assertEqual(Counter({"a": 3, "b": 3, "c": 3}), useCounter)

    def testOnlyValueIsChosenWithoutAskingTheGenerator(self) -> None:
        class FailingRandom:
            def choice(self, valueList):
                raise AssertionError(f"asked to choose from {valueList}")

        self.assertEqual(
            ["a1", "b1"],
            sorted(iterateShuffledByGroup(["a1"], str, FailingRandom()))
            + sorted(iterateShuffledByGroup(["b1"], lambda valueStr: valueStr[0], FailingRandom())),
        )
        useCounter = Counter({"a": 1})
        self.assertEqual("b", chooseLeastUsed(["a", "b"], useCounter, FailingRandom()))
        self.assertEqual(Counter({"a": 1, "b": 1}), useCounter)
        with self.assertRaises(AssertionError):
            chooseLeastUsed(["a", "b"], useCounter, FailingRandom())

    def testEveryEquallyUsedValueCanBeChosen(self) -> None:
        self.assertEqual(
            {"a", "b", "c"},
            {
                chooseLeastUsed(["a", "b", "c"], Counter(), random.Random(seedInt))
                for seedInt in range(50)
            },
        )


if __name__ == "__main__":
    unittest.main()
