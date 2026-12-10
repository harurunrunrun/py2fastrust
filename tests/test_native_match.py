"""match statements with value, singleton, capture, wildcard and or-patterns."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


CASES = {
    'values_captures_guards': ('def describe(n):\n    match n:\n        case 0:\n            return "zero"\n        case 1 | 2 | 3:\n            return "small"\n        case big if big > 100:\n            return "big " + str(big)\n        case None:\n            return "none"\n        case _:\n            return "other"\nfor v in [0, 2, 150, 50]:\n    print(describe(v))\ncommand = input().strip()\nmatch command:\n    case "go":\n        print("going")\n    case "stop" | "halt":\n        print("stopping")\n    case other:\n        print("unknown", other)\nx = 5\nmatch x:\n    case y if y < 0:\n        print("neg")\nprint(y)\nflag = True\nmatch flag:\n    case True:\n        print("yes")\n    case False:\n        print("no")\n', 'halt\n'),
}


class NativeMatchTests(unittest.TestCase):
    def test_values_captures_guards(self):
        compare(self, *CASES['values_captures_guards'])

    def test_exhaustive_case_returns_without_implicit_none(self):
        compare(self, '''def rank(value):
    match value:
        case 0:
            return 1
        case (1 | _) as captured:
            return captured + 4

print(-rank(0), -rank(2))
print(sorted([0, 2, 1], key=lambda value: -rank(value)))
''', '')

    def test_guarded_capture_can_still_fall_through(self):
        compare(self, '''def guarded(value):
    match value:
        case captured if captured > 0:
            return captured + 1

def next_case(value):
    match value:
        case captured if captured > 0:
            return captured
        case _:
            return captured - 1

print(guarded(2), guarded(0), next_case(0))
''', '')

    def test_mapping_extracts_keys_before_visiting_subpatterns(self):
        compare(self, '''match {"type": "route", "score": 3}:
    case {"type": "route", "score": rank}:
        print(rank)
match {1: 2}:
    case {2: rank}:
        print(rank)
    case {1: rank}:
        print(rank)

class Change:
    def __eq__(self, other):
        route["rank"] = 9
        return True

route = {"tag": Change(), "rank": 3}
match route:
    case {"tag": 7, "rank": before}:
        print(before, route["rank"])
''', '')

    def test_source_class_positional_keyword_and_inherited_fields(self):
        compare(self, '''class Pair:
    __match_args__ = ("rank",)
    def __init__(self, rank):
        self.rank = rank

class Child(Pair):
    def __init__(self, rank):
        self.rank = rank

match Pair(3):
    case Pair(rank):
        print(rank)
match Child(7):
    case Pair(rank=rank):
        print(rank)
match Child(8):
    case Child(rank):
        print(rank)

class Box:
    def __init__(self):
        self.items = [1]

box = Box()
match box:
    case Box(items=capture):
        capture.append(2)
print(box.items)
''', '')

    def test_or_pattern_captures_commit_once_before_guard(self):
        compare(self, '''match ("L", 3):
    case ("L", rank) | ("R", rank):
        print(rank)

match (1, "second"):
    case (rank, "failed") | (1, rank) if False:
        print("unexpected")
    case _:
        print(rank)

match (1, 2):
    case ((2 as first), second) | (first, second):
        print(first, second)

captured = "before"
match (1, 2):
    case (captured, 3) | (captured, 4):
        print("unexpected")
print(captured)

match [1, 2, 3]:
    case [0, *rest] | [1, *rest]:
        print(rest)
''', '')

    def test_unimplemented_structural_protocols_are_positioned(self):
        for source, reason in (
            ('match {1: 2}:\n    case {1: a, **rest}:\n        print(a)\n', 'ordered mapping remainder'),
            ('match 3:\n    case int():\n        print(1)\n', 'class extraction adapter'),
        ):
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(filename='match.py'))
                self.assertFalse(result.success)
                text = '\n'.join(map(str, result.diagnostics))
                self.assertIn(reason, text)
                self.assertIn('match.py:2:', text)
