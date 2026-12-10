"""Pure builtin type expressions in NamedTuple annotations are metadata."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


class NamedTupleTypeExpressionTests(unittest.TestCase):
    def test_builtin_generic_aliases_and_pep604_unions(self):
        compare(self, '''from typing import NamedTuple
class Move(NamedTuple):
    path: tuple[int, ...]
    gain: int | None
    notes: list[tuple[str, None | int]]
record = Move((3, 7), None, [("first", 2), ("last", None)])
print(record.path, record.gain, record.notes)
''', '')

    def test_type_expressions_do_not_coerce_fields(self):
        compare(self, '''from typing import NamedTuple
class Move(NamedTuple):
    value: int | None
    path: tuple[int, ...]
record = Move("left", (True, 2.0))
print(record.value, record.path)
''', '')

    def test_shadowed_generic_and_effectful_annotation_are_positioned(self):
        for preamble,expression in (('tuple=5\n','tuple[int]'),('', 'None | None'),
                                    ('def evaluate():return int\n','list[evaluate()]')):
            with self.subTest(expression=expression):
                result=transpile('from typing import NamedTuple\n'+preamble+
                                 'class Move(NamedTuple):\n value: '+expression+'\nprint(Move(7))\n')
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code,'E006')
                self.assertIn('NamedTuple field annotation',result.diagnostics[0].message)
