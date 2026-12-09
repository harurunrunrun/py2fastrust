"""Non-data method descriptors can be shadowed on only one instance."""

import shutil
import unittest

from tests import test_native_frame_splits as execution


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class InstanceDescriptorShadowTests(unittest.TestCase):
    exercise = execution.SplitExecutionTests.exercise

    def test_staticmethod(self):
        self.exercise("""class Source:
    @staticmethod
    def value():
        return 5

def replacement():
    return 11

first = Source()
second = Source()
original = first.value
first.value = replacement
current = first.value
print(first.value(), second.value(), Source.value(), original(), current())
""")

    def test_classmethod(self):
        self.exercise("""class Source:
    number = 7
    @classmethod
    def value(cls):
        return cls.number

def replacement():
    return 13

first = Source()
second = Source()
original = first.value
first.value = replacement
current = first.value
print(first.value(), second.value(), Source.value(), original(), current())
""")
