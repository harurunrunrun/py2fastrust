"""Direct indexing of retained range objects in every integer mode."""
import unittest

from test_native_exception_handlers import compare


class NativeRangeIndexingTests(unittest.TestCase):
    def test_index_and_negative_steps(self):
        compare(self, '''r = range(1, 9, 2)
print(r[2], r[-1], r[False], r[True])
descending = range(10, -4, -3)
print(descending[1], descending[-2])
for position in [-5, 4]:
    try:
        print(r[position])
    except IndexError as error:
        print(error)
try:
    print(r[1.5])
except TypeError as error:
    print(error)
''', '')

    def test_large_ranges_and_finite_receiver_alternatives(self):
        compare(self, '''def project(sequence, position):
    return sequence[position]

for flag in [True, False]:
    source = range(1, 9, 2) if flag else [7, 8, 9]
    print(project(source, 2))
r = range(-(1 << 62), (1 << 62) + 3)
print(r[1 << 62], r[-1], r[-(1 << 62)])
''', '')

    def test_bigint_index_beyond_pointer_size(self):
        compare(self, '''r=range(0, 10**40, 2)
print(r[10**30], r[-10**30])
try:
    print(r[10**41])
except IndexError as error:
    print(error)
''', '', integers=('bigint',))
