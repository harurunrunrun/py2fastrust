"""Literal keyword mappings keep original call-site evaluation and binding."""

import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


ORIGINAL = '''def gain(*, value):
    return value

print(gain(**{"value": 7}))
'''


ORDER = '''def mark(i):
    print("value", i)
    return i

def capture():
    print("callee")
    return receive

def receive(a, *, b, **kw):
    print("call", a, b, kw)

capture()(mark(1), **{"b": mark(2), "x": mark(3), "x": mark(4)},
          z=mark(5), **{}, **{"tail": mark(6)})
'''


MERGE_ERRORS = '''def mark(i):
    print("value", i)
    return i

def receive(a=0, **kw):
    print("call")

try:
    receive(a=mark(1), **{"a": mark(2), "x": mark(3)}, later=mark(4))
except TypeError as error:
    print(str(error))

try:
    receive(**{"a": mark(5)}, a=mark(6), x=mark(7), **{"y": mark(8)})
except TypeError as error:
    print(str(error))

try:
    receive(mark(9), **{"a": mark(10)}, later=mark(11))
except TypeError as error:
    print(str(error))

try:
    receive(**{"x'y": 1}, **{"x'y": 2})
except TypeError as error:
    print(str(error))
def exact(*, expected):
    return expected

try:
    exact(**{"x'y": 1})
except TypeError as error:
    print(str(error))
'''


CLASS_CALLS = '''class Count:
    def __init__(self, *, start):
        self.value = start

    def add(self, *, amount):
        return self.value + amount

counter = Count(**{"start": 6})
print(counter.add(**{"amount": 4}))
print(7, **{"end": "!"})
'''


class NativeLiteralKeywordTests(unittest.TestCase):
    def test_reported_keyword_only_call(self):
        compare(self, ORIGINAL, '', integers=('i64', 'bigint'))

    def test_capture_and_literal_overwrite_preserve_evaluation_order(self):
        compare(self, ORDER, '', integers=('i64', 'bigint'))

    def test_merge_errors_keep_their_original_evaluation_boundaries(self):
        compare(self, MERGE_ERRORS, '', integers=('i64', 'bigint'))

    def test_typed_constructor_method_and_builtin(self):
        compare(self, CLASS_CALLS, '', integers=('i64', 'bigint'))

    def test_unproved_mapping_keys_are_positioned(self):
        source = 'def gain(**kw): return kw\nkey = input()\nprint(gain(**{key: 7}))\n'
        result = transpile(source, TranspileOptions(filename='keys.py'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 3)
        self.assertIn('constant string keys', result.diagnostics[0].message)
