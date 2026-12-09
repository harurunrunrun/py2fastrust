"""Source classes expose their actual bases, MRO, and compiled docstrings."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ClassAncestryMetadataTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'ancestry': '''class Root:
    pass
class Middle(Root):
    pass
class Leaf(Middle):
    pass
classes = type(Leaf()).__mro__
print(Leaf.__bases__[0] is Middle, Root.__bases__[0] is object)
print(classes[0] is Leaf, classes[1] is Middle, classes[2] is Root)
print(tuple(owner.__name__ for owner in classes))
''',
        'doc': '''class Base:
    """  Route score.
        Second line.
    """
class Undocumented(Base):
    pass
class Empty(Base):
    ''
print(repr(Base.__doc__), Undocumented.__doc__, repr(Empty.__doc__))
''',
        'finite': '''class Root:
    'root'
class Child(Root):
    pass
owner = Child if input() else Root
print(owner.__doc__, owner.__bases__[0].__name__)
''',
    }
    inputs = {'finite': 'child\n'}

    def test_actual_classes_and_superclass_order(self):
        self.check('ancestry')

    def test_class_docstrings_are_local_and_preserve_blank_lines(self):
        self.check('doc')

    def test_metadata_of_finite_class_alternatives(self):
        self.check('finite')
