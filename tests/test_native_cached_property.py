"""Original cached_property decorators and ordinary instance cache slots."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare

CACHE = """
import functools as fun

class Rank:
    def __init__(self):
        self.attempts = 0

    @fun.cached_property
    def score(self):
        self.attempts += 1
        print('compute', self.attempts)
        if self.attempts == 1:
            raise ValueError('first miss')
        self.score = 99
        return 4

r = Rank()
try:
    print(r.score)
except ValueError as error:
    print(str(error))
print(r.score, r.score)
r.score += 3
print(r.score)
r.score = None
print(r.score, r.score)
del r.score
print(r.score)
q = Rank()
q.score = 12
print(q.score, q.attempts, r.score)
del q.score
try:
    del q.score
except AttributeError as error:
    print(str(error))
"""

ALIASES = """
from functools import cached_property as cached

class Rank:
    @cached
    def values(self):
        print('compute')
        return [4]

class Child(Rank):
    __slots__ = ()

a = Child()
b = Child()
values = a.values
values.append(8)
print(a.values, b.values, values is a.values, values is b.values)
del a.values
print(a.values, values is a.values)

class SlotsOnly:
    __slots__ = ()

    @cached
    def score(self):
        print('must not execute')
        return 4

try:
    print(SlotsOnly().score)
except TypeError as error:
    print(str(error))

try:
    del Rank().values
except AttributeError as error:
    print(str(error))
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeCachedPropertyTests(unittest.TestCase):
    def test_failed_getter_retry_and_instance_override(self):
        compare(self, CACHE, '')

    def test_inherited_cache_mutable_aliases_and_dict_requirement(self):
        compare(self, ALIASES, '')


class CachedPropertyBoundaries(unittest.TestCase):
    def test_constructor_and_class_side_metadata_are_positioned(self):
        for source in (
            'from functools import cached_property\nprint(cached_property(lambda self: 4))\n',
            'from functools import cached_property\nclass A:\n @cached_property\n def score(self):return 4\nprint(A.score)\n',
        ):
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertIn('cached_property', result.diagnostics[0].message)
