"""Explicit deepcopy memos preserve snapshots, original objects and aliases."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


SHARED = '''import copy
from copy import deepcopy as clone

state = [1]
memo = {}
alias = memo
first = copy.deepcopy(state, memo)
state.append(2)
second = clone(x=state, memo=alias)
print(first is second, first, second)
first.append(7)
print(clone(state, memo=memo))
alias.clear()
fresh = clone(state, memo)
print(fresh is first, fresh, first)
print(clone([4],memo={}), clone(state,memo=None))
'''

NESTED = '''from array import array
from copy import deepcopy

row = [3]
source = [row, row]
memo = dict()
initial = deepcopy(source, memo)
row.append(5)
same_row = deepcopy(row, memo=memo)
print(initial, same_row, initial[0] is same_row, initial[1] is same_row)

values = array('i', [6])
first = deepcopy(values, memo)
values.append(8)
second = deepcopy(values, memo=memo)
print(first is second, first, second)
for number in range(30):
    item = [number]
    actual = deepcopy(item, memo)
    if actual[0] != number:
        print('stale', number)
print(deepcopy([999], memo))
'''

OPTIONAL = '''from copy import deepcopy
source = [2]
maybe = {} if int(input()) else None
first = deepcopy(source, maybe)
source.append(3)
second = deepcopy(source, memo=maybe)
print(first is second, first, second)
'''


class DeepcopyMemoTests(unittest.TestCase):
    def test_shared_memo_alias_and_clear(self):
        compare(self,SHARED,'',integers=('i64','i128','bigint'))

    def test_nested_list_and_array_snapshots(self):
        compare(self,NESTED,'',integers=('i64','i128','bigint'))

    def test_optional_memo_has_fresh_none_branch(self):
        for flag in ('0\n','1\n'):
            with self.subTest(flag=flag):
                compare(self,OPTIONAL,flag,integers=('i64','i128','bigint'))

    def test_dictionary_entry_observation_remains_positioned(self):
        for statement in ('print(memo)', 'print(len(memo))', 'memo[2] = [7]'):
            result = transpile('from copy import deepcopy\nmemo = {}\ndeepcopy([4], memo)\n'+statement)
            self.assertFalse(result.success)
            self.assertEqual(result.diagnostics[0].code,'E006')
            self.assertIn('memo',result.diagnostics[0].message)
