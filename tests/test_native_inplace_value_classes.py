"""In-place operators on value layouts: certified sites mutate only unobserved objects."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


CLASS = '''class Mod:
    def __init__(self, v=0):
        self.v = v % 1009
    def __add__(self, other):
        return Mod(self.v + other.v)
    def __sub__(self, other):
        return Mod(self.v - other.v)
    def __mul__(self, other):
        if isinstance(other, Mod):
            return Mod(self.v * other.v)
        return Mod(self.v * other)
    def __iadd__(self, other):
        if isinstance(other, Mod):
            self.v += other.v
        else:
            self.v += other
        if self.v >= 1009:
            self.v -= 1009
        return self
    def __imul__(self, other):
        self.v = self.v * other.v % 1009
        return self
    def val(self):
        return self.v
'''

SELECTED = {
    'butterfly_loans_and_unique_accumulators': CLASS + '''
def transform(a):
    n = len(a)
    step = Mod(1)
    h = 1
    while h < n:
        for i in range(0, n, 2 * h):
            for j in range(i, i + h):
                left = a[j]
                right = a[j + h] * step
                a[j] = left + right
                a[j + h] = left - right
        step *= Mod(3)
        h *= 2
def combine(a, b):
    n, m = len(a), len(b)
    if n < m:
        n, m = m, n
        a, b = b, a
    ans = [Mod(0) for _ in range(n + m - 1)]
    for i in range(n):
        for j in range(m):
            ans[i + j] += a[i] * b[j]
    while len(a) < 8:
        a.append(Mod(0))
    transform(a)
    for i in range(len(b)):
        a[i] *= b[i]
    a = a[:n + m - 1]
    for i in range(len(a)):
        a[i] += 7
    return a, ans
def total_of(values):
    total = Mod(0)
    for value in values:
        total += value
    return total.val()
def run(xs, ys):
    first = list(map(Mod, xs))
    second = [Mod(y) for y in ys]
    total = total_of(first)
    done, plain = combine(first, second)
    return [x.val() for x in done], [x.val() for x in plain], total
print(run([3, 1, 4, 1, 5], [9, 2, 6]))
print(run([2, 7], [1, 8, 2, 8]))
''',
}

RETAINED = {
    'name_alias': CLASS + '''
def run():
    x = Mod(1)
    y = x
    x += Mod(2)
    return x.val(), y.val()
print(run())
''',
    'repeated_element': CLASS + '''
def run():
    row = [Mod(0)] * 3
    row[0] += Mod(5)
    return [t.val() for t in row]
print(run())
''',
    'kept_loan': CLASS + '''
def run():
    a = [Mod(i) for i in range(3)]
    keep = a[1]
    a[1] += Mod(5)
    return keep.val(), a[1].val()
print(run())
''',
    'slice_copy': CLASS + '''
def run():
    a = [Mod(1), Mod(2)]
    b = a[:]
    b[0] += Mod(5)
    return a[0].val(), b[0].val()
print(run())
''',
    'self_slice_with_live_caller': CLASS + '''
def shrink(a):
    a = a[:1]
    a[0] += Mod(5)
    return a
def run():
    xs = [Mod(1), Mod(2)]
    ys = shrink(xs)
    return xs[0].val(), ys[0].val()
print(run())
''',
    'self_slice_after_swap_with_live_caller': CLASS + '''
def shrink(a, b):
    a, b = b, a
    a = a[:1]
    a[0] += Mod(5)
    return a
def run():
    xs = [Mod(1), Mod(2)]
    ys = [Mod(3)]
    zs = shrink(xs, ys)
    return ys[0].val(), zs[0].val()
print(run())
''',
    'raise_after_receiver_write': '''class Acc:
    def __init__(self, v):
        self.v = v
    def __iadd__(self, other):
        self.v += other.v
        if self.v > 10:
            raise ValueError("big")
        return self
def grow(a):
    a[0] += Acc(5)
def run():
    a = [Acc(8)]
    try:
        grow(a)
    except ValueError as error:
        print("caught", error)
    return a[0].v
print(run())
''',
    'direct_dunder_call': CLASS + '''
def run():
    x = Mod(4)
    x.__iadd__(Mod(3))
    return x.val()
print(run())
''',
    'operand_read_after_write': '''class Box:
    def __init__(self, v):
        self.v = v
    def __iadd__(self, other):
        self.v += 1
        self.v += other.v
        return self
def run():
    x = Box(1)
    x += x
    return x.v
print(run())
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeInplaceValueClassTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_certified_sites_use_values(self):
        for name, source in SELECTED.items():
            with self.subTest(name=name):
                result = transpile(source, TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('type ClassHandle_0=ClassData_0;', result.rust_source)
                self.exercise(source, '')

    def test_observable_mutations_keep_references(self):
        for name, source in RETAINED.items():
            with self.subTest(name=name):
                result = transpile(source, TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertNotIn('type ClassHandle_0=ClassData_0;', result.rust_source)
                self.exercise(source, '')


if __name__ == '__main__':
    unittest.main()
