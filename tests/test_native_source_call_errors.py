"""Source function binding failures run Python's TypeError handlers."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SourceCallErrorTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'direct': '''def required(*, lane):
    print('entered', lane)
def positional(lane, /):
    print('entered', lane)
def mark():
    print('argument evaluated')
    return 7
try:
    required()
except TypeError as error:
    print(str(error))
try:
    positional(lane=mark())
except TypeError as error:
    print(str(error))
try:
    required(lane=3, other=mark())
except TypeError as error:
    print(str(error))
required(lane=4)
''',
        'keyword_pack': '''def required(identifier, /, *, lane, **opts):
    print(identifier, lane, opts)
saved = required
try:
    saved(5, identifier=6, extra=7)
except TypeError as error:
    print(str(error))
saved(8, lane=9, identifier=10)
''',
    }

    def test_direct_binding_errors_are_catchable(self):
        self.check('direct')

    def test_collected_keywords_do_not_hide_missing_required_parameters(self):
        self.check('keyword_pack')
