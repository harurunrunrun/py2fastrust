"""@dataclass(slots=True) keeps field semantics (#595)."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


REPORTED = '''from dataclasses import dataclass
@dataclass(slots=True)
class Ad:
    x: int
print(Ad(2).x)
'''

FIELDS = '''from dataclasses import dataclass
@dataclass(slots=True, frozen=False)
class P:
    x: int
    y: int = 5
    def total(self):
        return self.x + self.y
ps = [P(1), P(2, 3)]
ps[0].x += 10
print(ps, ps[0] == P(11), [p.total() for p in ps])
'''


class DataclassSlotsTests(unittest.TestCase):
    def test_reported_slotted_record(self):
        compare(self, REPORTED, '', integers=('i64', 'bigint'))

    def test_fields_defaults_methods_and_equality(self):
        compare(self, FIELDS, '', integers=('i64', 'bigint'))

    def test_observable_slot_behaviour_is_positioned(self):
        for extra in ('a = P(1)\na.z = 2\n', 'print(P(1).__slots__)\n', 'print(vars(P(1)))\n'):
            source = 'from dataclasses import dataclass\n@dataclass(slots=True)\nclass P:\n    x: int\n' + extra
            with self.subTest(extra=extra):
                result = transpile(source, TranspileOptions(integer='i64', license='none'))
                self.assertFalse(result.success)
                self.assertIn('slotted dataclass', str(result.diagnostics))


if __name__ == '__main__':unittest.main()
