"""Direct source NamedTuple methods receive the original typed tuple."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


class NamedTupleMethodTests(unittest.TestCase):
    def test_method_calls_and_defaults(self):
        compare(self, '''from typing import NamedTuple
class Move(NamedTuple):
    gain: int
    def bonus(self, value=2, /):
        return self.gain + value
    def score(self, *, multiplier=1):
        return self.bonus() * multiplier
print(Move(7).score(multiplier=3), Move(4).bonus(10))
''', '')

    def test_receiver_and_call_arguments_execute_in_order(self):
        compare(self, '''from typing import NamedTuple
class Move(NamedTuple):
    gain: int
    def score(self, weight, /):
        return self.gain * weight
def receiver():
    print("receiver")
    return Move(7)
def argument():
    print("argument")
    return 2
print(receiver().score(argument()))
''', '')

    def test_saved_source_record_method_is_positioned(self):
        result=transpile('''from typing import NamedTuple
class Move(NamedTuple):
    gain: int
    def score(self):
        return self.gain
saved = Move(7).score
print(saved())
''')
        self.assertFalse(result.success)
        self.assertIn('bound NamedTuple source method',result.diagnostics[0].message)
