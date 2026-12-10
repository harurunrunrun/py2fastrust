"""Source instance lookup invokes the correct native method and takes one path."""
import unittest

from test_native_exception_handlers import compare


class SourceAttributeHookTests(unittest.TestCase):
    def test_getattr_after_reading_plain_instance_fields(self):
        compare(self, '''class Move:
    def __init__(self):
        self.gain = 9
    def __getattr__(self, name):
        print("fallback", name)
        return 7

m = Move()
print(m.gain, m.missing)
del m.gain
print(m.gain)
''', '')

    def test_getattribute_intercepts_even_a_present_property(self):
        compare(self, '''class Move:
    @property
    def gain(self):
        print("getter")
        return 12
    def __getattribute__(self, name):
        print("hook", name)
        return 7

print(Move().gain)
''', '')

    def test_hook_can_produce_a_callable_before_arguments(self):
        compare(self, '''def selected(n):
    print("called", n)
    return n + 1

class Move:
    def option(self, n):
        return 100
    def __getattribute__(self, name):
        print("hook", name)
        return selected

def argument():
    print("argument")
    return 9

print(Move().option(argument()))
''', '')
