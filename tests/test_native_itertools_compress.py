"""itertools.compress consumes the two original typed cursors in CPython order."""
import unittest

from test_native_exception_handlers import compare


CURSORS = '''from itertools import compress as select

print(list(select([1, 2, 3], [1, 0, 1])))

data = iter([10, 20, 30, 40])
selectors = iter([1])
cursor = select(selectors=selectors, data=data)
alias = cursor
print(isinstance(cursor, select), next(alias), next(cursor, -1), next(data))
print(next(alias, -2), next(data, -3))

leftover = iter([True, False])
print(list(select([], leftover)), next(leftover))

original = iter([7, 0, 8, 1, 9, 1])
print(list(select(original, original)))
'''


TRUTH = '''from itertools import compress

class Switch:
    def __init__(self, value):
        self.value = value

    def __bool__(self):
        print("check", self.value)
        if self.value < 0:
            raise ValueError("broken selector")
        return self.value > 0

stream = compress([2, 4, 6], [Switch(0), Switch(-1), Switch(1)])
print("ready")
try:
    next(stream)
except ValueError as error:
    print(error)
print(next(stream), next(stream, -1))

try:
    compress(data=[1])
except TypeError as error:
    print(error)

try:
    compress([1], [1], 0)
except TypeError as error:
    print(error)
'''


class NativeItertoolsCompressTests(unittest.TestCase):
    def test_cursor_identity_and_exhaustion_order(self):
        compare(self, CURSORS, '', integers=('i64', 'bigint'))

    def test_selector_truth_and_errors(self):
        compare(self, TRUTH, '', integers=('i64', 'bigint'))
