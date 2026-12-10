"""Bundled SortedDict type predicates match upstream sortedcontainers 2.4.0."""
import unittest

from test_native_sortedcontainers import run


PROGRAM = '''from sortedcontainers import SortedDict as Ledger

ledger = Ledger({2: 8, 0: 4})
print(isinstance(ledger, dict), isinstance(ledger, (list, dict)), isinstance(ledger, list))
print(isinstance({1: 2}, Ledger), issubclass(Ledger, dict), issubclass(type(ledger), dict), issubclass(dict, Ledger))
print(isinstance(ledger, type({1: 2})))

class SortedDict:
    pass

print(isinstance(SortedDict(), dict), issubclass(SortedDict, dict))
'''


class NativeSortedDictTypeChecks(unittest.TestCase):
    def test_nominal_builtin_base(self):
        # Recorded with CPython 3.14 and upstream sortedcontainers 2.4.0.
        expected = 'True True False\nFalse True True False\nTrue\nFalse False\n'
        for integer, optimized, code, stdout in run(self, PROGRAM, ''):
            with self.subTest(integer=integer, optimized=optimized):
                self.assertEqual((code, stdout), (0, expected))
