"""Captured constructors preserve validation and nominal tuple fields."""
import unittest
from test_native_exception_handlers import compare
CASES={'non_none_initializer_result': 'class Item:\n'
                                ' def __init__(self,value):\n'
                                '  self.value=value\n'
                                '  return value\n'
                                'print(list(map(Item,[2])))\n',
 'named_tuple_callback': 'from typing import NamedTuple\n'
                         'class Point(NamedTuple):\n'
                         ' x:int\n'
                         'print([p.x for p in map(Point,[2,4])])\n'}
class ConstructorBoundaries(unittest.TestCase):
    def test_initializer_must_return_none(self):
        compare(self, CASES['non_none_initializer_result'], '')
    def test_nominal_tuple_callback_preserves_field_rows(self):
        compare(self, CASES['named_tuple_callback'], '')
