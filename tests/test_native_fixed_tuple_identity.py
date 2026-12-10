"""Proved fixed tuple identity needs no boxed tuple representation."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeFixedTupleIdentityTests(unittest.TestCase):
    def test_reported_ordinary_alias(self):
        compare(self, '''point=(int(input()),7)
other=point
print(point is other)
''', '6\n')

    def test_reported_framed_alias(self):
        compare(self, '''point=(int(input()),7)
other=point
try:
    print(point is other)
except ValueError:
    print(0)
''', '6\n')

    def test_local_parameter_and_chained_tuple_aliases(self):
        compare(self, '''def route(point):
    alias = point
    result = alias
    return point is alias is result, result is not alias
print(route((int(input()), 7)))
first = second = (int(input()), 8)
empty = ()
print(first is second is not empty)
''', '6\n5\n')

    def test_independent_runtime_allocations_and_evaluation_order(self):
        compare(self, '''first = (int(input()), 7)
second = (int(input()), 7)
print(first is second, first is not second is second)
print(first is second is (int(input()), 7))
print(int(input()))
''', '6\n6\n9\n')

    def test_mutable_binding_cannot_fake_alias_identity(self):
        source = '''first = (int(input()), 7)
other = first
first = (int(input()), 7)
print(first is other)
'''
        for code in (source, source.replace('print(first is other)', 'try:\n    print(first is other)\nexcept Exception:\n    pass')):
            result = transpile(code, TranspileOptions(license='none'))
            self.assertFalse(result.success)
            self.assertIn('comparison', result.diagnostics[0].message)
