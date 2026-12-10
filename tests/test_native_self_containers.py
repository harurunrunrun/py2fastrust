"""Typed self-only storage preserves native list and dict identities."""

import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_stdio as support


class SelfContainerTests(unittest.TestCase):
    setUpClass = classmethod(support.NativeStdioTests.setUpClass.__func__)
    tearDownClass = classmethod(support.NativeStdioTests.tearDownClass.__func__)
    compile = support.NativeStdioTests.compile
    differential = support.NativeStdioTests.differential

    def test_list_aliases_indices_and_owning_handles(self):
        self.differential('''items = []
alias = items
alias.append(items)
items.append(alias)
print(items[-1] is alias, len(items), bool(items), isinstance(alias,list), type(items) is list)
saved = items[0]
items[1] = alias
items.clear()
print(saved is items, len(saved), bool(alias))
other = []
other.append(other)
print(saved is other, other[0] is other)
''', profiles=(False,True))

    def test_dict_alias_and_distinct_keys(self):
        self.differential('''items = {}
alias = items
key = input()
items[key] = alias
alias['other'] = items
saved = alias[key]
print(saved is items, items['other'] is alias, len(items), bool(saved), isinstance(saved,dict), type(alias) is dict)
alias.clear()
print(len(saved), bool(items))
''', inputs=(b'first\n', b'other\n'), profiles=(False,True))

    def test_other_recursive_layouts_are_positioned(self):
        for source in ('a=[]\na.append(a)\na.append(1)\n', 'a=[]\nb=[]\na.append(b)\nb.append(a)\n',
                       'a=[]\na.append(a)\na.clear()\nprint(a == [])\n'):
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code, 'E006')

    def test_invalid_indices_and_keys_keep_python_errors(self):
        from tests.test_native_exception_handlers import compare

        compare(self, 'items=[]\nitems.append(items)\nitems[4]=items\n', '')
        compare(self, 'items={}\nitems["self"]=items\nprint(items["missing"] is items)\n', '')
