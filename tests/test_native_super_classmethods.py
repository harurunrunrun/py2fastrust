"""Immediate classmethod super calls keep the actual subclass reference."""
import unittest

from test_builtin_module_precedence import compare_native_files
from test_native_exception_handlers import compare


class SuperClassMethodsTests(unittest.TestCase):
    def test_reported_classmethod_keeps_actual_class(self):
        compare(self, '''class Planner:
    factor = 3

    @classmethod
    def cost(cls, value):
        return value * cls.factor

class Discount(Planner):
    factor = 5

    @classmethod
    def cost(cls, value):
        return super().cost(value) - 1

print(Discount.cost(4), Discount().cost(5), Planner.cost(6))
''', '')

    def test_nested_mro_lookup_keeps_the_same_cls(self):
        compare(self, '''class Base:
    @classmethod
    def run(cls, first, second=2, *, extra=0):
        return cls.factor * (first + second + extra)

class Mid(Base):
    factor = 2

    @classmethod
    def run(cls, value):
        return super().run(*(value,), extra=3)

class Last(Mid):
    factor = 3

    @classmethod
    def run(cls, value):
        return super().run(value=value) + 1

print(Mid().run(4), Last.run(4), Last().run(7))
''', '')

    def test_dynamic_args_literal_kwargs_and_inherited_instance_lookup(self):
        compare(self, '''class Base:
    factor = 1

    @classmethod
    def run(cls, first, second=2, *, extra=10):
        return cls.factor * (first + second + extra)

    @classmethod
    def named(cls, *, value):
        return cls.factor * value

class Mid(Base):
    factor = 2

    @classmethod
    def run(cls, args):
        return super().run(*args, extra=1)

    @classmethod
    def named(cls, value):
        return super().named(**{"value": value})

class Last(Mid):
    factor = 3

print(Mid.run([2]), Last.run([2, 4]), Last().run([1, 3]))
print(Mid.named(2), Last().named(3))
''', '')

    def test_base_function_uses_its_own_module(self):
        compare_native_files(self, {
            'base.py': '''scale = 10

class Base:
    @classmethod
    def run(cls, value):
        return scale * cls.factor + value
''',
            'main.py': '''from base import Base

scale = 99

class Child(Base):
    factor = 3

    @classmethod
    def run(cls, value):
        return super().run(value) + scale

class Other(Child):
    factor = 4

print(Child.run(5), Other.run(6))
''',
        })
