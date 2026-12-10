"""Retained base descriptors bind the actual receiver through super()."""
import unittest

from tests.test_native_exception_handlers import compare


class NativeSuperAttributesTests(unittest.TestCase):
    def test_property_lookup_starts_after_lexical_class(self):
        compare(self, '''class Base:
    @property
    def value(self):
        return self.offset

class Middle(Base):
    def __init__(self, offset):
        self.offset = offset

    @property
    def value(self):
        return super().value + 1

class Leaf(Middle):
    @property
    def value(self):
        return super().value * 2

print(Leaf(4).value)
''', '', integers=('i64', 'i128', 'bigint'))

    def test_reading_bound_base_method_retains_receiver(self):
        compare(self, '''class Base:
    def score(self, amount=4):
        return self.value + amount

class Planner(Base):
    def __init__(self, value):
        self.value = value

    def score(self, amount=4):
        return self.value - amount

    def remembered(self):
        return super().score

planner = Planner(5)
backup = planner.remembered()
planner.value = 9
print(backup(), backup(amount=2), planner.score())
''', '', integers=('i64', 'i128', 'bigint'))
