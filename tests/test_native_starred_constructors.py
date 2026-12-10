"""Fixed tuple expansion uses the original source and nominal record binders."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeStarredConstructorTests(unittest.TestCase):
    def test_reported_source_constructor(self):
        compare(self, '''class Move:
    def __init__(self, gain):
        self.gain=gain
args=(int(input()),)
print(Move(*args).gain)
''', '7\n')

    def test_reported_named_tuple_constructor(self):
        compare(self, '''from typing import NamedTuple
class Move(NamedTuple):
    gain: int
args=(int(input()),)
print(Move(*args).gain)
''', '7\n')

    def test_argument_order_and_defaults(self):
        compare(self, '''from typing import NamedTuple
def part(label, value):
    print(label)
    return value
class Move:
    def __init__(self, gain, label="default", /, *, bias=2):
        self.value = (gain + bias, label)
class Row(NamedTuple):
    gain: int
    label: str
    bias: int = 7
def score(make):
    return make(*part('tuple', (5, 'route')), bias=part('keyword', 4))
print(score(Move).value, Row(*part('record tuple', (5, 'route')), bias=part('record keyword', 4)))
print(Row(*(4,), label='fixed'))
print(Move(*(), *(6,)).value)
''', '')

    def test_original_call_binding_errors(self):
        compare(self, '''from typing import NamedTuple
def operands():
    print('operands')
    return (1,)
class Move:
    def __init__(self, value):
        self.value = value
class Row(NamedTuple):
    value: int
try:
    Move(*operands(), value=5)
except TypeError as error:
    print(error)
try:
    Row(*(), bad=3)
except TypeError as error:
    print(error)
''', '')

    def test_new_return_and_captured_nominal_callable(self):
        compare(self, '''from typing import NamedTuple
class Score:
    def __new__(cls, gain, bias=3):
        return gain + bias
class Row(NamedTuple):
    value: int
print(Score(*(4,), bias=2))
print(list(map(Row, [1, 2])))
class Second:
    def __new__(cls, gain):
        return gain + 10
Factory = Score
def rebound_operand():
    global Factory
    Factory = Second
    return (5,)
print(Factory(*rebound_operand()), Factory(*(5,)))
''', '')

    def test_runtime_length_constructor_expansion_is_positioned(self):
        result = transpile('''class Move:
    def __init__(self, gain):
        self.gain = gain
args = list(map(int, input().split()))
print(Move(*args).gain)
''', TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 5)
        self.assertIn('fixed-length tuple', result.diagnostics[0].message)
