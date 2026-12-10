"""Mixed iterable and iterator choices retain the selected cursor state."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MixedIteratorSourcesTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_break_and_second_loop_keep_the_original_cursor(self):
        self.exercise("""flag = int(input())
original = reversed(range(5))
print(next(original))
order = range(2) if flag else original
for value in order:
    print(value)
    break
print(next(original, -1))
for value in order:
    print(value)
print(next(original, -1))
""", ("0\n", "1\n"), modes=("i64", "bigint"))

    def test_iter_keeps_identity_and_fresh_list_pulls_see_mutation(self):
        self.exercise("""flag = int(input())
values = [1, 2]
existing = iter([7, 8, 9])
print(next(existing))
order = values if flag else existing
chosen = iter(order)
print(chosen is existing, next(chosen))
values.append(3)
for value in order:
    print(value)
print(next(chosen, -1), next(existing, -1))
""", ("0\n", "1\n"), modes=("i64", "bigint"))

    def test_callbacks_and_noniterable_error_run_only_for_the_selected_branch(self):
        self.exercise("""def convert(value):
    print('call', value)
    return value * 2

flag = int(input())
existing = map(convert, [2, 3])
order = [8, 9] if flag == 0 else existing if flag == 1 else 7
try:
    for value in order:
        print(value)
        break
except TypeError as error:
    print(str(error))
print(next(existing, -1))
""", ("0\n", "1\n", "2\n"), modes=("i64", "bigint"))

    def test_independent_mixed_sources_at_one_call_site(self):
        self.exercise("""flag = int(input())
forward = iter([1, 2])
backward = reversed(range(4))
left = [8, 9] if flag else forward
right = backward if flag else range(3)
for first, second in zip(left, right):
    print(first, second)
    break
print(next(forward, -1), next(backward, -1))
""", ("0\n", "1\n"), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
