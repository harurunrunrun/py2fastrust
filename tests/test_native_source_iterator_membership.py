"""Source iterator membership follows CPython's pull order and comparison protocol."""
import unittest

from test_native_exception_handlers import compare


ORDER = '''class Route:
    def __iter__(self):
        return iter([7])

print(7 in Route(), 6 not in Route())

class Token:
    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        print("compare", self.value, other.value)
        return self.value == other.value

class Shared:
    def __init__(self, cursor):
        self.cursor = cursor

    def __iter__(self):
        print("iter")
        return self.cursor

wanted = Token(3)
tail = Token(5)
source = iter([Token(0), wanted, tail])
container = Shared(source)
print(wanted in container, next(source).value)

class Direct:
    def __iter__(self):
        print("iter Direct")
        return iter([1])

    def __contains__(self, value):
        print("contains Direct", value)
        return False

print(1 in Direct())
'''


ERRORS = '''class BadRoute:
    def __init__(self, kind):
        self.kind = kind

    def __iter__(self):
        if self.kind == 1:
            raise TypeError("original message")
        if self.kind == 2:
            raise ValueError("value error from iter")
        return iter([7])

for kind in range(3):
    try:
        print(7 in BadRoute(kind))
    except TypeError as error:
        print(error)
    except ValueError as error:
        print(error)

class FloatRoute:
    def __init__(self, value):
        self.value = value

    def __iter__(self):
        return iter([self.value])

nan = float("nan")
print(nan in FloatRoute(nan), float("nan") in FloatRoute(nan))
'''


class NativeSourceIteratorMembershipTests(unittest.TestCase):
    def test_short_circuit_and_original_iterator(self):
        compare(self, ORDER, '', integers=('i64', 'bigint'))

    def test_iter_callback_errors_and_nan_identity(self):
        compare(self, ERRORS, '', integers=('i64', 'bigint'))
