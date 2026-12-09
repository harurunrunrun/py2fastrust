"""Float starts work for retained streams and provably empty iterables."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class FloatSumStartTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'retained': '''stream = (x*x/2 for x in [1, 2])
print(next(stream))
print(sum(stream, 1.25), sum(stream, start=-0.0))
''',
        'source_generator': '''def terms():
    yield 1.0
    yield 1e-17
    yield -1.0
stream = terms()
print(sum(stream, start=0.0))
print(sum(stream, 1.25))
''',
        'empty': '''start = float('nan')
print(sum([], 1.25), sum([], -0.0), sum([], 1+2j))
print([sum([], start)] == [start])
''',
    }

    def test_retained_generator_expression(self):
        self.check('retained')

    def test_source_generator(self):
        self.check('source_generator')

    def test_empty_list_starts_and_float_identity(self):
        self.check('empty')
