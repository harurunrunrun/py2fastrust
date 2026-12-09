"""Dict fromkeys keeps its factory and uses normal Python argument order."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class FromkeysCallableTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'retained': '''from collections import defaultdict
factory = dict.fromkeys
def receiver():
    print('receiver evaluated')
    return {3: 1}
method = receiver().fromkeys
shared = [4]
first = factory([1, 2, 1], shared)
second = method([3, 2], shared)
shared.append(8)
print(first, second, first[1] is first[2] is shared)
stored = defaultdict.fromkeys
print(stored([2]).default_factory, stored([2], 3)[2])
''',
        'expanded': '''def make():
    print('tuple evaluated')
    return ([1, 2, 1], [])
values = dict.fromkeys(*(), *make())
values[1].append(7)
print(values)
''',
        'binding': '''def mark(value):
    print('argument', value)
    return value
try:
    dict.fromkeys(*())
except TypeError as error:
    print(str(error))
try:
    dict.fromkeys(mark([1, 2]), value=mark(4))
except TypeError as error:
    print(str(error))
factory = dict.fromkeys
try:
    factory(mark([1]), mark(2), mark(3))
except TypeError as error:
    print(str(error))
''',
    }

    def test_retained_factory_and_instance_receiver(self):
        self.check('retained')

    def test_fixed_tuple_expansion_and_shared_fill(self):
        self.check('expanded')

    def test_binding_errors_are_catchable(self):
        self.check('binding')
