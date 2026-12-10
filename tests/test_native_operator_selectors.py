"""Typed operator selectors use source fields, original methods and captures."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare

SELECTORS = """
from heapq import nlargest
from operator import attrgetter, methodcaller
from operator import methodcaller as save_call

bonus = 11

class Score:
    scale = 4

    def __init__(self, points):
        self.points = points

    def value(self, amount=0, *, offset=2):
        return self.points + amount + offset + bonus

class Row:
    def __init__(self, score):
        self.score = score

s = Score(5)
t = Score(2)
row = Row(s)
arg = 3
method = save_call('value', arg, offset=8)
arg = 0
print(method(s), method(t), methodcaller('value')(t))
print(attrgetter("score.points", "score.scale")(row))
s.scale = 12
print(attrgetter("score.scale", "score.points", "score.scale")(row))
method_one = attrgetter("score.value")(row)
print(method_one(4))
rows = [Row(t), row]
pts = attrgetter('score.points')
print([r.score.points for r in nlargest(1, rows, key=pts)])
print([r.points for r in sorted([s, t], key=method)])
"""


ERRORS = """
from operator import attrgetter, methodcaller
class Row:
    value = 4
    def f(self, arg):
        return arg

row = Row()
try:
    print(attrgetter("missing")(row))
except AttributeError as error:
    print(str(error))
try:
    print(methodcaller("missing")(row))
except AttributeError as error:
    print(str(error))
try:
    print(methodcaller("value")(row))
except TypeError as error:
    print(str(error))
try:
    print(methodcaller("f", extra=8)(row))
except TypeError as error:
    print(str(error))
try:
    print(attrgetter(3))
except TypeError as error:
    print(str(error))
try:
    print(methodcaller())
except TypeError as error:
    print(str(error))
try:
    print(attrgetter("value")())
except TypeError as error:
    print(str(error))
try:
    print(methodcaller("f")(row, x=1))
except TypeError as error:
    print(str(error))
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeOperatorSelectorTests(unittest.TestCase):
    def test_fields_dotted_lookup_callbacks_and_bound_method(self):
        compare(self, SELECTORS, '')

    def test_binding_and_missing_attribute_errors(self):
        compare(self, ERRORS, '')


class OperatorSelectorBoundaries(unittest.TestCase):
    def test_dynamic_member_names_are_positioned(self):
        source = 'from operator import attrgetter\nprint(attrgetter(input()))\n'
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertIn('literal member names', result.diagnostics[0].message)
