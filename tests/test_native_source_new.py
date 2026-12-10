"""Source __new__ receives the exact class and can bypass __init__."""
import unittest

from test_native_exception_handlers import compare


class NativeSourceNewTests(unittest.TestCase):
    def test_reported_scalar_new(self):
        compare(self, '''class Move:
    def __new__(cls, gain):
        return gain + 1
print(Move(7))
''', '')

    def test_static_new_defaults_arguments_and_initializer_bypass(self):
        compare(self, '''events = []
def observed(value):
    events.append(value)
    return value
class Move:
    scale = 2
    def __new__(cls, value=observed(4), *, limit=8):
        events.append(value)
        return min(value * cls.scale, limit)
    def __init__(self, required, other):
        raise ValueError('unexpected initializer')
factory = Move
print(factory(), factory(observed(7), limit=10), events)
print(Move.__new__(Move, 2))
print(list(map(Move, [1, 3])))
''', '')

    def test_inherited_new_receives_the_actual_class(self):
        compare(self, '''class Parent:
    offset = 4
    @staticmethod
    def __new__(cls, gain):
        return cls.offset + gain
class Child(Parent):
    offset = 7
    def __init__(self, gain):
        raise ValueError('unexpected initializer')
def invoke(factory, value):
    return factory(value)
print(invoke(Parent, 3), invoke(Child, 3))
''', '')

    def test_noninstance_results_and_binding_errors(self):
        compare(self, '''class Payload:
    def __init__(self, value):
        self.value = value
class Selector:
    def __new__(cls, value, *, active=True):
        if active:
            return Payload(value)
        return None
    def __init__(self):
        raise ValueError('unexpected initializer')
value = Selector(9)
if value is not None:
    print(value.value)
print(Selector(3, active=False))
try:
    Selector()
except TypeError as error:
    print(error)
''', '')

    def test_new_exception_traceback(self):
        compare(self, '''class Move:
    def __new__(cls, gain):
        raise ValueError('entry')
Move(5)
''', '')
