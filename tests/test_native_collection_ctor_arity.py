"""Invalid collections constructor calls raise after evaluating their arguments."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class CollectionConstructorArityTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'argument_order': '''from collections import Counter, defaultdict
def mark(value):
    print('argument', value)
    return [value]
try:
    Counter(mark(3), mark(4), tag=mark(5))
except TypeError as error:
    print(str(error))
try:
    defaultdict(list, {3: [2]}, mark(6))
except TypeError as error:
    print(str(error))
''',
        'factory_precedence': '''from collections import defaultdict
class Factory:
    def __call__(self):
        print('factory invoked')
        return []
try:
    defaultdict(7, {}, [])
except TypeError as error:
    print(str(error))
try:
    defaultdict(Factory(), {}, [])
except TypeError as error:
    print(str(error))
''',
    }

    def test_excess_positional_operands_keep_evaluation_order(self):
        self.check('argument_order')

    def test_defaultdict_checks_factory_before_dictionary_arity(self):
        self.check('factory_precedence')
