"""A retained generator's running guard rejects reentry through compiled callbacks."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RetainedReentrantNextTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'caught': '''def nested():
    return next(alias)
def pick(value):
    try:
        nested()
    except ValueError as error:
        print(str(error))
    return value
moves = (pick(value) for value in [1, 2])
alias = moves
print(list(moves))
print(next(alias, 9))
''',
        'uncaught_inside': '''def pick(value):
    next(moves)
    return value
moves = (pick(value) for value in [1, 2])
try:
    next(moves)
except ValueError as error:
    print(str(error))
print(next(moves, 9))
''',
        'direct': '''moves = (next(moves) for value in [1])
print(next(moves))
''',
    }

    def test_caught_reentry_preserves_outer_cursor(self):
        self.check('caught')

    def test_unhandled_reentry_closes_outer_cursor(self):
        self.check('uncaught_inside')

    def test_direct_reentry_reports_original_traceback(self):
        self.check('direct')
