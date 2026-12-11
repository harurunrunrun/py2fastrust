"""Settled module containers used only in place keep Python results with direct storage."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_lambda_callbacks as helpers


CASES = {
    'persistent_nodes': '''import sys
from array import array
MOD = 998244353
left = array('I', [0])
right = array('I', [0])
total = array('I', [0])
def node(x, y, v):
    left.append(x)
    right.append(y)
    total.append(v % MOD)
    return len(total) - 1
def build(values, lo, hi):
    if hi - lo == 1:
        return node(0, 0, values[lo])
    mid = (lo + hi) // 2
    a = build(values, lo, mid)
    b = build(values, mid, hi)
    return node(a, b, total[a] + total[b])
def point(k, lo, hi, i, v):
    if hi - lo == 1:
        return node(0, 0, v)
    mid = (lo + hi) // 2
    if i < mid:
        a = point(left[k], lo, mid, i, v)
        return node(a, right[k], total[a] + total[right[k]])
    b = point(right[k], mid, hi, i, v)
    return node(left[k], b, total[left[k]] + total[b])
roots = [build([i * 7 % 11 for i in range(16)], 0, 16)]
for step in range(20):
    roots.append(point(roots[step // 2], 0, 16, step * 5 % 16, step * 1000003))
print([total[r] for r in roots], len(total), total[-1], left[-2])
''',
    'list_places_and_errors': '''counts = [0] * 5
history = []
def bump(i, by):
    counts[i] += by
    counts[-1 - i] -= 1
    history.append(counts[i] * 2)
    return len(history)
for i in range(4):
    bump(i % 5, i + 1)
print(counts[0], counts[-1], counts[2], len(counts), history[-1], len(history))
try:
    bump(9, 1)
except IndexError as error:
    print("IndexError", error)
try:
    history[100] = 1
except IndexError as error:
    print("IndexError", error)
''',
    'array_range_errors': '''from array import array
small = array('B', [1, 2])
def put(i, v):
    small[i] = v
    return small[i]
print(put(0, 255), put(-1, 7), len(small))
try:
    put(1, 256)
except OverflowError as error:
    print("OverflowError", error)
''',
    'aliased_and_iterated_stay_shared': '''data = [1, 2, 3]
view = data
def grow(x):
    data.append(x)
    return sum(data)
seen = [4]
def scan():
    out = 0
    for v in seen:
        out += v
    return out
printed = [5]
def show():
    printed.append(6)
    print(printed)
print(grow(4), view, scan())
show()
''',
    'function_initialized_storage': '''def init(n):
    global data
    data = [2] * n
def update(i):
    if i == 0:
        return data[-1]
    data[i] += data[i - 1]
    return data[i] + update(i - 1)
try:
    print(data[1 // 0])
except NameError as error:
    print(error)
for n in (3, 5):
    init(n)
    print(update(n - 1), len(data), data[-1])
try:
    data[-6] = 2
except IndexError as error:
    print(error)
''',
    'direct_callers_after_init': '''class Marker:pass
def read(i):
    return data[i]
def route(i):
    if i > 0:
        return route(i - 1)
    return read(i)
def run(n):
    global data
    data = [2] * n
    return route(n)
print(run(2), run(4))
''',
    'direct_caller_before_init': '''class Marker:pass
def read(i):
    return data[i]
def run(n):
    global data
    if n == 0:
        return read(0)
    data = [2] * n
    return read(0)
try:
    print(run(0))
except NameError as error:
    print(error)
print(run(2))
''',
    'packed_columns': '''def init(n):
    global left, right, sums
    left = [0] * n
    right = [1] * n
    sums = [7] * n
def update(i):
    left[i], right[i] = right[i], left[i]
    sums[i] += left[i]
    return sums[i]
try:
    print(right[0])
except NameError as error:
    print(error)
for n in (4, -1, 2):
    init(n)
    print(len(left), len(right), len(sums))
    if n > 0:
        print(update(-1), left[-1], right[-1], sums[0])
    try:
        right[n if n > 0 else 0] = 8
    except IndexError as error:
        print(error)
''',
    'unrelated_columns': '''def init(n):
    global left, right
    left = [3] * n
    right = [4] * n
def read_left(i):
    return left[i]
def read_right(j):
    return right[j]
init(3)
print(read_left(-1), read_right(0), len(right))
''',
    'different_sizes': '''def init(n):
    global left, right
    left = [3] * n
    n += 1
    right = [4] * n
init(3)
print(len(left), len(right), left[-1], right[-1])
''',
    'effectful_index_keeps_selected_list': '''def init(n):
    global data
    data = [n]
def change_index():
    init(9)
    return 0
init(4)
print(data[change_index()], data[0])
''',
    'effectful_update_keeps_selected_list': '''def init(n):
    global data
    data = [n]
def change_value():
    init(9)
    return 8
init(4)
data[0] += change_value()
print(data[0])
''',
    'late_append': '''def init(n):
    global data, other
    data = [1] * n
    other = [2] * n
def put(i):
    data.append(other[i])
def read(i):
    return data[i] + other[i]
try:
    put(10)
except NameError as error:
    print(error)
for n in (2, 4):
    init(n)
    put(-1)
    print(len(data), len(other), data[-1], read(-1))
''',
    'effectful_append_keeps_selected_list': '''def init(n):
    global data
    data = [n]
def change_value():
    init(9)
    return 8
init(4)
data.append(change_value())
print(len(data), data[0])
''',
    'function_initialized_alias': '''def init(n):
    global data
    data = [n]
init(4)
alias = data
init(9)
data[0] += 1
print(alias[0], data[0])
''',
    'rebound_and_late_bindings': '''def use():
    return late[0]
try:
    print(use())
except NameError as error:
    print("NameError", error)
late = [8]
again = [1]
def rebind():
    global again
    again = [again[0] + 1]
    return again[0]
print(use(), rebind(), rebind())
''',
}


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class NativeModuleDataTests(unittest.TestCase):
    setUpClass = classmethod(helpers.NativeLambdaCallbackTests.setUpClass.__func__)
    tearDownClass = classmethod(helpers.NativeLambdaCallbackTests.tearDownClass.__func__)
    exercise = helpers.NativeLambdaCallbackTests.exercise

    def test_programs_match_cpython(self):
        for name, source in CASES.items():
            with self.subTest(name=name):
                self.exercise(source, '')

    def test_in_place_containers_use_direct_storage(self):
        for mode in ('i64', 'i128'):
            with self.subTest(mode=mode):
                result = transpile(CASES['persistent_nodes'], TranspileOptions(integer=mode))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('class_data_get_', result.rust_source)
                # Plain statics: no thread-local access or borrow flag per element.
                self.assertIn('static CLASS_DATA_0:ClassDataCell<', result.rust_source)
                self.assertNotIn("name 'total' is not defined", result.rust_source)

    def test_function_initialized_list_uses_direct_storage(self):
        for mode in ('i64', 'i128'):
            with self.subTest(mode=mode):
                result = transpile(CASES['function_initialized_storage'], TranspileOptions(integer=mode))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('class_data_get_', result.rust_source)
                self.assertIn('class_data_bound_', result.rust_source)

    def test_direct_call_paths_check_only_when_initialization_can_be_skipped(self):
        for name,needs_check in (('direct_callers_after_init',False),('direct_caller_before_init',True)):
            source = CASES[name]
            result = transpile(source, TranspileOptions(integer='i64',compact=False))
            self.assertTrue(result.success,result.diagnostics)
            self.assertIn('class_data_get_',result.rust_source)
            pattern = r'(?<!fn )class_data_bound_\d+\(\)'
            if needs_check:
                self.assertRegex(result.rust_source,pattern)
            else:
                self.assertNotRegex(result.rust_source,pattern)
            self.exercise(source,'')

    def test_equal_adjacent_repeats_use_packed_storage(self):
        for mode in ('i64', 'i128'):
            with self.subTest(mode=mode):
                result = transpile(CASES['packed_columns'], TranspileOptions(integer=mode))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('ClassDataCell<Vec<[NativeInt;3]>>', result.rust_source)

    def test_packed_columns_keep_accesses_after_separate_allocation_retry(self):
        source=CASES['packed_columns'].replace('in (4, -1, 2)', 'in (4, 2, 3, -1)')
        result=transpile(source,TranspileOptions(integer='i64',compact=False))
        self.assertTrue(result.success,result.diagnostics)
        reserve='let mut data=Vec::new();if data.try_reserve_exact(count).is_err(){return false;}'
        self.assertEqual(result.rust_source.count(reserve),1)
        code=result.rust_source.replace(reserve,'if count==2{return false;}'+reserve)
        expected=subprocess.run([sys.executable,'-c',source],capture_output=True,text=True,check=True,timeout=10)
        with tempfile.TemporaryDirectory(prefix='pytors-packed-list-retry-') as directory:
            rust=Path(directory)/'case.rs'
            binary=Path(directory)/'case'
            rust.write_text(code)
            build=subprocess.run(['rustc','--edition=2021','-O',str(rust),'-o',str(binary)],
                                 capture_output=True,text=True,timeout=120)
            self.assertEqual(build.returncode,0,build.stderr)
            actual=subprocess.run([binary],capture_output=True,text=True,check=True,timeout=10)
            self.assertEqual((actual.stdout,actual.stderr),(expected.stdout,expected.stderr))

    def test_resizable_list_uses_separate_direct_storage(self):
        for mode in ('i64', 'i128'):
            with self.subTest(mode=mode):
                result = transpile(CASES['late_append'], TranspileOptions(integer=mode))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('class_data_push_', result.rust_source)
                self.assertIn('class_data_bound_', result.rust_source)
                self.assertNotIn('class_data_pack_', result.rust_source)

    def test_unrelated_lists_keep_separate_storage(self):
        for name in ('different_sizes', 'unrelated_columns'):
            with self.subTest(name=name):
                result = transpile(CASES[name], TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertIn('class_data_get_', result.rust_source)
                self.assertNotIn('class_data_pack_', result.rust_source)

    def test_effectful_access_and_alias_keep_shared_handles(self):
        for name in ('effectful_index_keeps_selected_list', 'effectful_update_keeps_selected_list',
                     'effectful_append_keeps_selected_list', 'function_initialized_alias'):
            with self.subTest(name=name):
                result = transpile(CASES[name], TranspileOptions(integer='i64'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertNotIn('class_data_', result.rust_source)

    def test_observed_containers_keep_shared_handles(self):
        result = transpile(CASES['aliased_and_iterated_stay_shared'], TranspileOptions(integer='i64'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('class_data_', result.rust_source)


if __name__ == '__main__':
    unittest.main()
