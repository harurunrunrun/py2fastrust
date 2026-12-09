"""Saved deque methods mutate and read their original queue."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DequeBoundMethodTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'aliases': '''from collections import deque
q = deque([1, 2], maxlen=3)
old = q
append = q.append
appendleft = q.appendleft
pop = q.pop
popleft = q.popleft
rotate = q.rotate
q = deque([9])
append(3)
append(4)
print(list(old), list(q))
rotate(-1)
appendleft(7)
print(popleft(), pop(), list(old))
''',
        'errors': '''from collections import deque
q = deque([3])
take = q.popleft
rotate = q.rotate
def mark():
    print('argument evaluated')
    return 8
try:
    take(mark())
except TypeError as error:
    print(str(error))
rotate()
print(take())
try:
    take()
except IndexError as error:
    print(str(error))
''',
    }

    def test_saved_operations_keep_receiver_and_maxlen(self):
        self.check('aliases')

    def test_saved_methods_keep_arity_and_empty_errors(self):
        self.check('errors')
