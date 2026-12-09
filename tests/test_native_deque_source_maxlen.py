"""The deque length parser raises TypeError for instances without __index__."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DequeSourceMaxlenTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'construct': '''from collections import deque
class Limit:
    def __int__(self):
        print('called __int__')
        return 3
def limit():
    print('evaluated limit')
    return Limit()
try:
    print(deque([4, 8], maxlen=limit()))
except TypeError as error:
    print(str(error))
print(deque([4, 8], maxlen=1))
''',
        'initialize': '''from collections import deque
class Limit:
    pass
class Derived(Limit):
    pass
q = deque([3, 7], maxlen=3)
try:
    q.__init__([8], maxlen=Derived())
except TypeError as error:
    print(str(error))
print(q, q.maxlen)
''',
    }

    def test_invalid_maxlen_ignores_int_slot(self):
        self.check('construct')

    def test_invalid_reinitialization_keeps_queue(self):
        self.check('initialize')
