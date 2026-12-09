"""Explicit keyword arguments are packed into a fresh typed dictionary."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class VariadicKeywordTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'positional_only': '''def mark(label, value):
    print(label)
    return value
def rank(id, /, *rest, limit=1, **opts):
    return id, rest, limit, opts
print(rank(mark('pos', 3), mark('rest', 4), id=mark('id', 5), limit=mark('limit', 6), opts=mark('opts', 'tail')))
print(rank(2))
''',
        'fresh': '''def pack(**opts):
    return opts
first = pack(z=3, y='text')
second = pack(z=7)
first['patched'] = 9
print(first, second, first is second)
''',
        'captured': '''def pack(**opts):
    return opts['score']
def invoke(fn):
    return fn(score=7)
class Score:
    def __init__(self, **opts):
        self.value = opts['score']
    def change(self, **opts):
        self.value = opts['score']
s = Score(score=5)
change = s.change
change(score=8)
print(s.value, invoke(pack))
''',
    }

    def test_positional_only_names_and_evaluation_order(self):
        self.check('positional_only')

    def test_dictionary_is_fresh_and_retains_keyword_order(self):
        self.check('fresh')

    def test_captured_function_and_class_arguments(self):
        self.check('captured')
