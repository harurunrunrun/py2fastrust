"""Zero-argument dictionary methods bind and evaluate captured calls correctly."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DictNoArgsBindingTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_direct_and_captured_binding_precede_mutation(self):
        self.exercise("""original = {1: [2]}
target = original
saved_clear = target.clear
saved_copy = target.copy
target = {2: [3]}

def mark(label):
    print(label)
    return 5

try:
    target.clear(mark("clear positional"), reject=mark("clear keyword"))
except TypeError as error:
    print(str(error), target)
try:
    target.copy(mark("copy positional"))
except TypeError as error:
    print(str(error), target)
try:
    saved_clear(mark("saved clear"))
except TypeError as error:
    print(str(error), original)
try:
    saved_copy(deep=mark("saved copy"))
except TypeError as error:
    print(str(error), original)

snapshot = saved_copy()
original[1].append(7)
saved_clear()
print(original, target, snapshot)
""", ("",), modes=("i64", "bigint"))

    def test_defaultdict_and_counter_select_the_bound_method(self):
        self.exercise("""from collections import Counter, defaultdict

counter = Counter([3, 3])
defaulted = defaultdict(int, {3: 1})
selected = counter if int(input()) else defaulted

try:
    selected.copy(9)
except TypeError as error:
    print(str(error))
try:
    selected.clear(bad=5)
except TypeError as error:
    print(str(error))
try:
    selected.clear(9)
except TypeError as error:
    print(str(error))

saved_copy = selected.copy
saved_clear = selected.clear
try:
    saved_copy(self=9)
except TypeError as error:
    print(str(error))
try:
    saved_clear(9)
except TypeError as error:
    print(str(error))
snapshot = saved_copy()
saved_clear()
print(selected, snapshot, snapshot[5])
""", ("0\n", "1\n"), modes=("i64", "bigint"))

    def test_captured_copy_reuses_storage_families_across_loops(self):
        self.exercise("""values = {0: 8}
for index in range(4):
    take_snapshot = values.copy
    values = take_snapshot()
    duplicate = values.copy
    values = duplicate()
    values[index] = index * index
print(values)
""", ("",), modes=("i64", "bigint"))
