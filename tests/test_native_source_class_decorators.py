"""Typed source decorators apply around class definition before publishing."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


class SourceClassDecoratorTests(unittest.TestCase):
    def test_factory_and_application_order(self):
        compare(self, '''def label(name):
    print("select", name)
    def decorate(cls):
        print("apply", name, cls.__name__)
        return cls
    return decorate

@label("outer")
@label("inner")
class Bid:
    print("body")
    def score(self):
        return 2

print(Bid().score())
''', '')

    def test_total_ordering_uses_root_and_short_circuits_equality(self):
        compare(self, '''from functools import total_ordering as order
@order
class Bid:
    def __init__(self, score):
        self.score = score
    def __lt__(self, other):
        print("lt", self.score, other.score)
        return self.score < other.score
    def __eq__(self, other):
        print("eq", self.score, other.score)
        return self.score == other.score

a = Bid(1)
b = Bid(2)
c = Bid(1)
print(a < b, a <= b, a >= b, a > b)
print(b > a, b >= a, c <= a, c > a)
''', '')

    def test_total_ordering_propagates_not_implemented(self):
        compare(self, '''from functools import total_ordering
@total_ordering
class Bid:
    def __lt__(self, other):
        print("root")
        return NotImplemented

try:
    print(Bid() >= Bid())
except TypeError as error:
    print(error)
''', '')

    def test_total_ordering_keeps_default_equality_identity(self):
        compare(self, '''from functools import total_ordering
@total_ordering
class Bid:
    def __lt__(self, other):
        return False

bid = Bid()
print(bid <= bid, bid <= Bid(), bid > bid, bid > Bid())
''', '')

    def test_plain_decorator_retains_class_value(self):
        compare(self, '''def deco(cls):
    return cls

@deco
class Bid:
    score: int

print(Bid)
''', '')

    def test_total_ordering_requires_a_root_at_definition(self):
        compare(self, '''from functools import total_ordering
@total_ordering
class Bid:
    print("body")
print("unreachable")
''', '')

    def test_replacing_the_class_has_a_positioned_diagnostic(self):
        result = transpile('def replacement(cls): return 7\n@replacement\nclass Bid: pass\nprint(Bid)\n')
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 2)
        self.assertIn('stable decorated class layout', result.diagnostics[0].message)
