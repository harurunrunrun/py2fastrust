"""Runtime-arity zip checks lengths with the original ordered source pulls."""
import shutil
import unittest

import test_native_class_iterators as iterator_tests


CASES = {
    'captured_strict': """combine = zip
rows = [[1, 2], [3, 4]]
flag = [1]
stream = combine(*rows, strict=flag)
flag.clear()
rows[1].append(5)
print(next(stream), next(stream))
try:
    print(next(stream))
except ValueError as error:
    print(str(error))
print(next(stream, 'done'))
print(list(combine(*rows, strict=flag)))
""",
    'ordered_shorter': """def mark(value):
    print('pull', value)
    return value

left = map(mark, [1, 2, 3])
middle = map(mark, [4, 5])
right = map(mark, [6])
extra = map(mark, [7, 8])
rows = [left, middle, right, extra]
stream = zip(*rows, strict=True)
print(next(stream))
try:
    print(next(stream))
except ValueError as error:
    print(str(error))
print(next(extra))
try:
    print(next(stream))
except ValueError as error:
    print(str(error))
print(next(right, 'done'))
""",
    'ordered_longer': """def mark(value):
    print('pull', value)
    return value

rows = [map(mark, [1]), map(mark, [2]), map(mark, [3, 6, 9]), map(mark, [4, 7])]
stream = zip(*rows, strict=True)
print(next(stream))
for attempt in range(3):
    try:
        print(next(stream, 'done'))
    except ValueError as error:
        print(str(error))
print(next(stream, 'done'))
""",
    'non_stop_probe_failure': """def mark(value):
    if value < 0:
        raise KeyError('probe')
    return value

rows = [map(mark, [1]), map(mark, [2, -1, 3])]
stream = zip(*rows, strict=True)
print(next(stream))
print(next(stream, 'done'))
""",
    'stop_probe_is_exhaustion': """def mark(value):
    if value < 0:
        raise StopIteration(value)
    return value

rows = [map(mark, [1, -1]), map(mark, [2, -2, 3])]
stream = zip(*rows, strict=True)
print(next(stream))
print(next(stream, 'done'))
try:
    print(next(stream))
except ValueError as error:
    print(str(error))
""",
    'arity_and_keyword_binding': """rows = [[1, 2]]
print(list(zip(*rows, strict=True)))
rows.clear()
print(list(zip(*rows, strict=True)))
try:
    zip(*rows, bad=1, strict=True)
except TypeError as error:
    print(str(error))
try:
    zip(*rows, bad=1)
except TypeError as error:
    print(str(error))
""",
    'truth_before_iter': """class Flag:
    def __bool__(self):
        print('strict truth')
        return True

class Row:
    def __init__(self, value):
        self.value = value
    def __iter__(self):
        print('iter', self.value)
        return iter([self.value])

rows = [Row(1), Row(2)]
print(list(zip(*rows, strict=Flag())))
""",
    'only_empty_rows': """rows = [[], []]
print(list(zip(*rows, strict=True)))
""",
    'empty_literal_rows': """rows = []
print(list(zip(*rows, strict=True)))
""",
}


@unittest.skipUnless(shutil.which('rustc'), 'rustc required')
class ZipExpansionTests(unittest.TestCase):
    cases = CASES
    check = iterator_tests.IteratorExecutionTests.check

    def test_captured_strict(self):
        self.check('captured_strict')

    def test_failure_and_resumption_follow_pull_order(self):
        for case in ('ordered_shorter', 'ordered_longer', 'non_stop_probe_failure', 'stop_probe_is_exhaustion'):
            with self.subTest(case=case):
                self.check(case)

    def test_construction_and_keyword_binding(self):
        for case in ('arity_and_keyword_binding', 'truth_before_iter', 'only_empty_rows', 'empty_literal_rows'):
            with self.subTest(case=case):
                self.check(case)
