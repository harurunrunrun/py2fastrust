"""Canonical recursion-limit imports use the same state as the sys module."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ImportedRecursionLimitTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'limits': '''import sys
from sys import getrecursionlimit as read, setrecursionlimit as change
print(read(), sys.getrecursionlimit())
change(2000)
print(read(), sys.getrecursionlimit())
sys.setrecursionlimit(3000)
print(read())
try:
    change(0)
except ValueError as error:
    print(str(error))
print(read())
''',
        'signature': '''from sys import getrecursionlimit, setrecursionlimit
try:
    getrecursionlimit(1)
except TypeError as error:
    print(str(error))
try:
    setrecursionlimit()
except TypeError as error:
    print(str(error))
print(getrecursionlimit())
''',
    }

    def test_imports_share_limit_with_sys(self):
        self.check('limits')

    def test_imported_signature_errors(self):
        self.check('signature')
