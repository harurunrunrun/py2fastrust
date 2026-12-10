"""Fixed and variable-length tuples share one native hash key family."""
import unittest

from test_native_exception_handlers import compare


class MixedTupleKeyTests(unittest.TestCase):
    def test_set_merges_equal_keys_across_both_layouts(self):
        compare(self, '''states = [tuple(map(int, input().split()))]
allowed = set(states)
allowed.add((1, 2))
allowed.add((1, 2, 0))
print(len(allowed), (1, 2) in allowed, (1,) in allowed)
print((1, 2, 0) in allowed, states[0] in allowed)
allowed.discard((1, 2))
print(len(allowed), states[0] in allowed)
''', '1 2\n')

    def test_dict_preserves_first_key_when_an_equivalent_layout_updates(self):
        compare(self, '''parsed = tuple(map(int, input().split()))
cost = {parsed: 1, (1, 2): 2, (): 0}
cost[(True, 2)] = 3
print(cost, cost[parsed], cost.get((1,)), cost.get((1, 2)))
''', '1 2\n')
