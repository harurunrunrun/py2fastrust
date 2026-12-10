"""Closed source identity-key containers follow CPython reference behavior."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


KEYS = '''class Move:
    def __hash__(self):
        return 7

print(len({Move(): 1}))

class Candidate:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        """Every candidate has the same hash."""
        return -(+True)

first = Candidate(3)
alias = first
other = Candidate(3)
entries = {first: 1, other: 2}
entries[alias] = 4
first.value = 9
print(len(entries), entries[first], entries[other], alias in entries, Candidate(3) not in entries)
print(entries.get(Candidate(4), -9), list(entries)[0] is first)
print(entries.copy()[alias])

class Plain:
    pass

plain = Plain()
default = {plain: 7}
print(default[plain], Plain() in default)
'''


SET_KEYS = """class Bid:
    def __init__(self):
        self.score = 4

first = Bid()
second = Bid()
alias = first
entries = {first, second, alias}
print(len(entries), alias in entries, Bid() not in entries)
first.score = 9
entries.add(alias)
entries.update([alias, Bid()])
entries.remove(second)
entries.discard(Bid())
try:
    entries.remove(Bid())
except KeyError:
    print('missing')
print(len(entries), second in entries, first in entries)
copy = entries.copy()
print(copy == entries, first in copy)
constructed = set([second, first, second])
print(len(constructed), second in constructed)
"""


class NativeSourceHashKeyTests(unittest.TestCase):
    def test_hash_collisions_keep_keys_distinct_and_aliases_shared(self):
        compare(self, KEYS, '', integers=('i64', 'bigint'))

    def test_default_object_set_keys_keep_aliases_and_distinct_instances(self):
        compare(self, SET_KEYS, '', integers=('i64', 'bigint'))

    def test_observing_address_dependent_set_order_is_positioned(self):
        source = 'class Key:\n    pass\nprint(list({Key(), Key()}))\n'
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertIn('allocation-dependent order', result.diagnostics[0].message)

    def test_effectful_hash_and_custom_equality_keep_diagnostics(self):
        controls = (
            ('def __hash__(self): print("hash"); return 7', '{Key(): 1}', 'constant integer method'),
            ('def __eq__(self, other): return True', '{Key(): 1}', 'default object equality'),
            ('def __hash__(self): return 7', '{Key()}', 'default object hash'),
        )
        for method, display, reason in controls:
            with self.subTest(method=method, display=display):
                source = f'class Key:\n    {method}\nprint(len({display}))\n'
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertIn(reason, result.diagnostics[0].message)
