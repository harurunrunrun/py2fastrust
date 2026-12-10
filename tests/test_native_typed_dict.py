"""Static TypedDict class declarations and their builtin dict results."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeTypedDictTests(unittest.TestCase):
    def test_keyword_fields_use_ordinary_dictionary_semantics(self):
        compare(self, '''from typing import TypedDict

class Move(TypedDict):
    gain: int

print(Move(gain=7)["gain"])
factory = Move
route = factory({"gain": 3}, gain="higher", extra=True)
print(route, type(route) is dict)
print(Move(), dict(route))
print(factory(*({"gain": 9},)))
''', '')

    def test_qualified_base_inheritance_and_class_checks(self):
        compare(self, '''import typing as t
from typing import NotRequired as OptionalField, ReadOnly

class Move(t.TypedDict, total=False):
    gain: int
    steps: OptionalField[list[int]]

class Route(Move, total=True):
    source: ReadOnly[str]

steps = [2]
move = Move(gain=7, steps=steps)
route = Route(move, source="start")
route["source"] = "finish"
steps.append(3)
print(route, move, issubclass(Route, dict), Route.__name__)
try:
    print(isinstance(route, Route))
except TypeError as error:
    print(str(error))
try:
    print(issubclass(Route, Move))
except TypeError as error:
    print(str(error))
try:
    Route({}, {})
except TypeError as error:
    print(str(error))
''', '')

    def test_dynamic_metadata_uses_report_a_source_position(self):
        cases = (
            ('from typing import TypedDict\nclass Move(TypedDict):\n    gain: int\n'
             'print(Move.__required_keys__)\n', 'TypedDict class attribute', 4),
            ('from typing import TypedDict\ndef annotation():\n    print("effect")\n    return int\n'
             'class Move(TypedDict):\n    gain: annotation()\n', 'runtime evaluation', 6),
            ('from typing import TypedDict\nMove = TypedDict("Move", {"gain": int})\n',
             'functional typing.TypedDict', 2),
        )
        for source, reason, line in cases:
            with self.subTest(reason=reason):
                result = transpile(source, TranspileOptions(filename='typed.py'))
                self.assertFalse(result.success)
                self.assertIn(reason, result.diagnostics[0].message)
                self.assertEqual(result.diagnostics[0].line, line)
