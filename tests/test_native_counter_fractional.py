"""Counter retains Python numeric count types and finite fractional ordering."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class CounterFractionalTests(unittest.TestCase):
    def test_missing_zero_and_typed_mutation(self):
        compare(self, """\
from collections import Counter
c = Counter({'a': 0.5, 'b': True}, e=-0.0)
print(c['a'], c['missing'], c.get('missing'), list(c), type(c['missing']).__name__)
c.update(['a', 'new'])
c.update({'a': 0.25, 'added': 0.125}, b=0.25)
c.subtract(['a', 'absent'])
c.subtract({'added': 0.625}, b=0.5)
c['e'] = -0.25
print(list(c.items()))
print(list(Counter(c).items()), c.total())
c.clear()
print(c.total(), type(c.total()).__name__)
""", '')

    def test_order_keeps_large_integer_precision_and_insertion_order(self):
        compare(self, """\
from collections import Counter
c = Counter(lo=9007199254740992.0, hi=9007199254740993, equal=9007199254740992,
            zero=0, negative_zero=-0.0, small=0.25, tied=0.25)
print(c.most_common())
print(c.most_common(1), c.most_common(4), c.most_common(10))
print(c.most_common(0), c.most_common(-1))
print(c)
""", '')

    def test_total_and_lazy_elements(self):
        compare(self, """\
from collections import Counter
c = Counter(first=1e16, second=1.0, third=-1e16)
print(c.total())
c = Counter(a=2, b=0.0, d=2)
items = c.elements()
print(next(items), next(items))
try:
    print(next(items))
except TypeError as error:
    print(str(error))
print(next(items), next(items), next(items, 'done'))
""", '')

    def test_fractional_algebra_remains_positioned(self):
        for operation in ('a + b', 'a - b', 'a | b', 'a & b', '+a', '-a', 'a == b', 'a <= b'):
            with self.subTest(operation=operation):
                source = ('from collections import Counter\n'
                          'a = Counter(x=0.5)\nb = Counter(x=1)\n'
                          f'print({operation})\n')
                result = transpile(source, TranspileOptions(filename='fractional.py'))
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].line, 4)
                self.assertIn('require integral counts', result.diagnostics[0].message)
