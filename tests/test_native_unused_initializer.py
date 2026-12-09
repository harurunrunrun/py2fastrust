"""Only reached class allocations generate their initializer wrappers."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class UnusedInitializerTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'unused': '''def default():
    print('default evaluated')
    return 3
class Base:
    def __init__(self, n=default()):
        self.n = n
class Child(Base):
    pass
print(4, Child)
''',
        'annotated': '''class Base:
    def __init__(self, n: int):
        self.n = n
class Child(Base):
    pass
print(4)
''',
        'captured': '''class Base:
    def __init__(self, n):
        self.n = n
class Unused(Base):
    pass
class Child(Base):
    pass
def build(factory):
    return factory(7)
print(build(Child).n)
''',
    }

    def test_unused_inherited_initializers(self):
        for name in ('unused', 'annotated'):
            with self.subTest(case=name):
                self.check(name)

    def test_reachable_inherited_initializer(self):
        self.check('captured')
