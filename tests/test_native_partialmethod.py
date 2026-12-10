"""Partialmethod captures native method arguments and binds the actual receiver."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


class PartialMethodTests(unittest.TestCase):
    def test_retained_method_and_overridden_keywords(self):
        compare(self, '''from functools import partialmethod
class Van:
    def __init__(self, bias):
        self.bias = bias
    def estimate(self, work, /, *, weight):
        return self.bias + work * weight
    offer = partialmethod(estimate, weight=2)

van = Van(1)
saved = van.offer
van = Van(40)
print(saved(6), saved(6, weight=3), van.offer(6))
''', '')

    def test_positional_capture_precedes_invocation_arguments(self):
        compare(self, '''import functools as tools
def initial():
    print("capture")
    return 7
class Van:
    def estimate(self, fixed, work, /):
        return (fixed, work)
    offer = tools.partialmethod(estimate, initial())

def argument():
    print("argument")
    return 4
print(Van().offer(argument()))
''', '')

    def test_class_access_keeps_positioned_unbound_boundary(self):
        result=transpile('''from functools import partialmethod
class Van:
    def estimate(self, work):
        return work
    offer = partialmethod(estimate, 7)
print(Van.offer(Van()))
''')
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].code,'E006')
        self.assertIn('partialmethod',result.diagnostics[0].message)
