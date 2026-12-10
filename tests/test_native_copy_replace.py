"""copy.replace keeps nominal NamedTuple and shallow field semantics."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


SOURCE_RECORD = '''import copy
from typing import NamedTuple

class Route(NamedTuple):
    cost: int
    notes: list

def observed(tag, value):
    print(tag)
    return value

notes = [4]
original = Route(1, notes)
changed = copy.replace(observed('original', original), cost=observed('change', 'revised'))
print(original, changed, changed.notes is original.notes, type(changed) is Route)
notes.append(8)
print(original.cost, changed.cost, changed.notes, copy.replace(changed))
'''

FINITE_RECORDS = '''from collections import namedtuple
from copy import replace as renew

Small = namedtuple('Small', 'cost')
WithLabel = namedtuple('WithLabel', 'cost label')
original = Small(1) if int(input()) else WithLabel(2, 'route')
print(renew(original, cost=5))
try:
    print(renew(original, label='changed'))
except TypeError as error:
    print(error)
'''

ERRORS = '''from collections import namedtuple
from copy import replace

Route = namedtuple('Route', 'obj cost')
print(replace(Route(1, 2), obj=4))

def marked(n):
    print('evaluated', n)
    return n

try:
    replace(Route(1, 2), extra=marked(3), different=marked(4))
except TypeError as error:
    print(error)
try:
    replace(obj=marked(5))
except TypeError as error:
    print(error)
try:
    replace(Route(1, 2), marked(6), cost=marked(7))
except TypeError as error:
    print(error)
try:
    replace(marked(8))
except TypeError as error:
    print(error)
'''


class CopyReplaceTests(unittest.TestCase):
    def test_source_named_tuple_replaces_only_changed_fields(self):
        compare(self,SOURCE_RECORD,'',integers=('i64','i128','bigint'))

    def test_functional_named_tuples_dispatch_by_nominal_record(self):
        for value in ('0\n','1\n'):
            with self.subTest(value=value):
                compare(self,FINITE_RECORDS,value,integers=('i64','i128','bigint'))

    def test_argument_and_field_failures_keep_evaluation_order(self):
        compare(self,ERRORS,'',integers=('i64','i128','bigint'))

    def test_source_replace_protocol_is_positioned(self):
        result = transpile('''import copy
class Box:
    def __replace__(self, **changes):
        return self
print(copy.replace(Box(), item=1))
''')
        self.assertFalse(result.success)
        self.assertIn('__replace__',result.diagnostics[0].message)
