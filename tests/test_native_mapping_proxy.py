"""Independent CPython checks for live typed mappingproxy values."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class MappingProxyTests(unittest.TestCase):
    def test_live_owner_identity_lookup_and_copy(self):
        compare(self, '''from types import MappingProxyType as Proxy

owner = {1: 2}
a = Proxy(mapping=owner)
alias = a
b = owner.keys().mapping
c = owner.values().mapping
values = a.values()
snapshot = a.copy()
owner[2] = 7
print(alias is a, a is b, a is owner, a == owner, a == b, isinstance(a, Proxy))
print(a[2], b[2], c[2], a.get(3, 9), a.get(4))
print(2 in a, len(a), bool(a), list(a), list(values), list(a.items()))
print(str(a), repr(a), dict(a), snapshot)
''', '', integers=('i64', 'bigint'))

    def test_lookup_delegates_missing_behavior_to_the_original_mapping(self):
        compare(self, '''from collections import Counter, defaultdict
from types import MappingProxyType

calls = []

def factory():
    calls.append(1)
    return 19

mapping = defaultdict(factory, {1: 2})
proxy = MappingProxyType(mapping)
print(proxy.get(7, 9), 7 in proxy, calls)
print(proxy[7], 7 in proxy, mapping[7], calls)
print(proxy[7], calls)

counts = Counter([1, 1, 2])
counts_view = MappingProxyType(counts)
print(counts_view[7], counts_view.get(7, 9), 7 in counts_view, list(counts_view))
''', '', integers=('i64', 'bigint'))

    def test_write_and_delete_errors_keep_receiver_operands_and_owner_state(self):
        compare(self, '''owner = {1: 2}
proxy = owner.items().mapping

def operand(label, value):
    print(label)
    return value

try:
    proxy[operand('set key', 1)] = operand('set value', 7)
except TypeError as error:
    print(str(error))
try:
    del proxy[operand('delete key', 1)]
except TypeError as error:
    print(str(error))
try:
    proxy[operand('augmented key', 1)] += operand('augmented value', 7)
except TypeError as error:
    print(str(error))
print(owner, proxy[1])
''', '', integers=('i64', 'bigint'))

    def test_mapping_consumers_read_entries_instead_of_counting_or_unpacking_keys(self):
        compare(self, '''from collections import Counter, defaultdict
from types import MappingProxyType

owner = {(1, 2): 7, (3, 4): 8}
proxy = MappingProxyType(owner)
updated = {(0, 0): 1}
updated.update(proxy)
print(updated, {**proxy})
print(defaultdict(int, proxy)[(1, 2)])
counts = Counter(proxy)
counts.update(proxy)
counts.subtract(proxy)
print(counts[(1, 2)], counts[(3, 4)])
print(list(proxy), list(owner))
''', '', integers=('i64', 'bigint'))

    def test_mutating_method_has_a_read_only_diagnostic(self):
        result = transpile('owner = {1: 2}\nproxy = owner.keys().mapping\nproxy.clear()\n',
                           TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertIn('read-only mappingproxy', result.diagnostics[0].message)
        self.assertIn('clear', result.diagnostics[0].message)

    def test_unsolved_mapping_consumers_do_not_treat_proxies_as_other_types(self):
        source = 'owner = {(1, 2): 7, 3: 4}\nproxy = owner.keys().mapping\n'
        controls = (('subject = proxy if int(input()) else [((1, 2), 9)]\nprint(dict(subject))\n',
                     'mapping-versus-pairs dispatch'),
                    ('match proxy:\n    case {3: value}: print(value)\n',
                     'mappingproxy patterns'))
        for tail, reason in controls:
            with self.subTest(source=tail):
                result = transpile(source + tail, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertIn(reason, result.diagnostics[0].message)
