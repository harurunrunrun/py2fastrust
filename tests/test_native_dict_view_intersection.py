"""Dictionary-view intersections preserve Python's selected source items."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeDictViewIntersectionTests(unittest.TestCase):
    def test_reported_view_and_set_operands(self):
        compare(self, '''d={1:2}
keys=d.keys()
allowed={1}
print(len(keys & allowed))
print(len({1:2}.items() & {(1,2)}))
print(len({1} & {1:2}.keys()))
''', '')

    def test_size_and_operand_kind_select_retained_elements(self):
        compare(self, '''small = {True: 1}
large = {True: 1, False: 5}
exact = {1}
frozen = frozenset({1})
int_keys = {1: 2}.keys()
print(small.keys() & exact, exact & small.keys())
print(large.keys() & exact, exact & large.keys())
print(small.keys() & frozen, frozen & small.keys())
print(small.keys() & int_keys, int_keys & small.keys())
print(large.keys() & int_keys, int_keys & large.keys())
print({True: 2}.items() & {(1, 2)}, {1: 2}.items() & {(True, 2)})
''', '')

    def test_live_mapping_order_and_union_sources(self):
        compare(self, '''def make(flag):
    if flag:
        data = {33: 1, 65: 2, 1: 3, 97: 4, 129: 5}
    else:
        data = {1: 3, 33: 1, 97: 4, 65: 2, 129: 5}
    view = data.keys()
    data[161] = 6
    return view
allowed = {193, 65, 1, 225, 33, 97, 129, 161}
for flag in (True, False):
    view = make(flag)
    print(list(view & allowed), list(view & {33, 161, 1, 97}))
    print(list(view & {1: 3, 65: 2, 33: 1}.keys()))
print(len({}.keys() & {1}), len({}.items() & {(1, 2)}))
''', '')

    def test_unhashable_items_keep_a_positioned_boundary(self):
        source = "print({1: []}.items() & {(1, 2)})"
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 1)
        self.assertIn('hash', result.diagnostics[0].message)
