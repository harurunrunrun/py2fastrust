"""Literal functional tuple factories are nominal, typed source constructors."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


class FunctionalNamedTupleTests(unittest.TestCase):
    def test_typing_factory_keeps_tuple_protocols_and_repr(self):
        compare(self, '''from typing import NamedTuple
Move = NamedTuple("Move", [("gain", int), ("route", str)])
alias = Move
value = alias(gain=7, route="east")
print(value, value[0], value.gain, value._fields)
print(tuple(value))
''', '')

    def test_collections_factory_defines_field_order_and_shared_values(self):
        compare(self, '''import collections as col
Route = col.namedtuple("Route", "start, end payload")
rows = [2]
value = Route(7, end=9, payload=rows)
rows.append(3)
print(value, value.payload)
Point = col.namedtuple("Point", ["size"])
try:
    Point()
except TypeError as error:
    print(error)
''', '')

    def test_dynamic_factory_fields_get_a_positioned_diagnostic(self):
        result=transpile('from collections import namedtuple\n'
                         'fields = input()\nRecord = namedtuple("Record", fields)\n')
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].code,'E006')
        self.assertIn('literal ordered sequence',result.diagnostics[0].message)
