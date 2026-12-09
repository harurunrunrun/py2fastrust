"""Deque searches call source equality with CPython's mutation semantics."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DequeRichSearchTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'search': '''from collections import deque
class Key:
    def __init__(self, value):
        self.value = value
    def __eq__(self, other):
        print('compare', self.value, other.value)
        return self.value == other.value
first = Key(2)
q = deque([first, Key(3), Key(2)])
print(q.count(first))
print(q.index(Key(2), 1, 3))
q.remove(Key(2))
print([value.value for value in q])
''',
        'mutation': '''from collections import deque
class Key:
    def __init__(self, value):
        self.value = value
    def __eq__(self, other):
        q.append(self)
        return self.value == other.value
q = deque([Key(2)])
try:
    q.count(Key(2))
except RuntimeError as error:
    print(str(error))
print(q.index(Key(2)))
try:
    q.index(Key(3))
except RuntimeError as error:
    print(str(error))
try:
    q.remove(Key(2))
except IndexError as error:
    print(str(error))
print(len(q))
''',
    }

    def test_rich_equality_and_same_object_shortcut(self):
        self.check('search')

    def test_comparison_mutation_error_order(self):
        self.check('mutation')
