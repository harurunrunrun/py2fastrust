"""Local SortedDict item cursors retain list-valued payloads across pulls."""
from pathlib import Path
import os
import subprocess
import sys
import unittest

from test_native_sortedcontainers import run


EXACT = '''from sortedcontainers import SortedDict

def solve():
    ledger = SortedDict({0: [4]})
    print([(k, sum(v)) for k, v in ledger.items()])

solve()
'''

SHARED_VALUES = '''from sortedcontainers import SortedDict

def solve():
    shared = [4]
    ledger = SortedDict({2: [6], 0: shared})
    rows = [row for key, row in ledger.items()]
    rows[0].append(5)
    print(rows, shared, rows[0] is shared)

solve()
'''

EXPLICIT_ITERATOR = '''from sortedcontainers import SortedDict

def solve():
    held = [4]
    ledger = SortedDict({2: [6], 0: held})
    cursor = iter(ledger.items())
    key, row = next(cursor)
    row.append(5)
    ledger[2].append(1)
    print(key, row, row is held, list(cursor), ledger[0])

solve()
'''

class NativeSortedDictLocalItemsTests(unittest.TestCase):
    def compare(self, source, upstream):
        package = Path(__file__).resolve().parents[1] / 'py2fastrust/vendor/sortedcontainers'
        python = subprocess.run([sys.executable, '-S', '-c', source], env={**os.environ, 'PYTHONPATH': str(package)},
                                capture_output=True, text=True, check=True, timeout=30)
        self.assertEqual(python.stdout, upstream)
        for integer, optimized, status, output in run(self, source, ''):
            with self.subTest(integer=integer, optimized=optimized):
                self.assertEqual((status, output), (0, python.stdout))

    def test_local_comprehension(self):
        self.compare(EXACT, '[(0, 4)]\n')

    def test_sorted_order_and_mutable_aliases(self):
        self.compare(SHARED_VALUES, '[[4, 5], [6]] [4, 5] True\n')

    def test_retained_iterator_next_and_resumption(self):
        self.compare(EXPLICIT_ITERATOR, '0 [4, 5] True [(2, [6, 1])] [4, 5]\n')
