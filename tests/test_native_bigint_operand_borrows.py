"""Big-integer operations borrow local operands without changing evaluation
order: a later operand that rebinds the local still sees CPython's values."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
import test_native_mapping_mutations as execution


SOURCE = '''def run(n):
    x = 10 ** 30 + n
    y = 3
    total = 0
    for i in range(n):
        total += x - y + i
        if x > total:
            y += 1
    a = x + (x := 7)
    b = (y := y + 1) - y
    c = y < (y := 0)
    return total, a, b, c, x, y
print(run(5))
'''


LOOP = '''def run(n):
    x = 10 ** 30 + n
    y = 3
    total = 0
    for i in range(n):
        total += x - y + i
        if x > total:
            y += 1
        elif total >= y:
            y = y - i
    return total, x, y
print(run(6))
'''


class BigIntOperandBorrows(unittest.TestCase):
    def test_locals_are_borrowed(self):
        result = transpile(LOOP, TranspileOptions(integer='bigint', license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('&(native_var_', result.rust_source)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_matches_cpython(self):
        for source in (LOOP, SOURCE):
            with self.subTest(source=source.splitlines()[-1]):
                execution.NativeMappingMutationTests.compare(self, source, integer_policy=True)


if __name__ == '__main__':
    unittest.main()
