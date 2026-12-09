"""Read the original property callbacks and CPython's compiled documentation."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class PropertyMetadataTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'decorator': '''class Box:
    @property
    def score(self):
        """  route gain
          second line
        """
        return 4
box = Box()
read = Box.score.fget
print(read(box), Box.score.fget(box), box.score)
print(repr(Box.score.__doc__), Box.score.fset is None, Box.score.fdel is None)
''',
        'explicit': '''class Box:
    def __init__(self):
        self.value = 1
def read(box):
    'implicit'
    return box.value
def write(box, value):
    box.value = value
def reset(box):
    box.value = 0
descriptor = property(read, write, reset, 'explicit')
box = Box()
descriptor.fset(box, 7)
print(descriptor.fget(box), descriptor.__doc__)
descriptor.fdel(box)
print(box.value, property().__doc__)
''',
        'dynamic': '''def read(obj):
    'first'
    return 4
def alternate(obj):
    return 7
position = int(input())
descriptor = property(read if position else alternate, doc=3 if position == 2 else None)
print(descriptor.__doc__)
''',
    }
    cases.update({'implicit_none': cases['dynamic'], 'explicit_number': cases['dynamic']})
    inputs = {'dynamic': '1\n', 'implicit_none': '0\n', 'explicit_number': '2\n'}

    def test_decorator_exposes_getter_and_multiline_doc(self):
        self.check('decorator')

    def test_constructor_exposes_callbacks_and_explicit_doc(self):
        self.check('explicit')

    def test_documentation_follows_captured_values(self):
        for name in ('dynamic', 'implicit_none', 'explicit_number'):
            with self.subTest(case=name):
                self.check(name)
