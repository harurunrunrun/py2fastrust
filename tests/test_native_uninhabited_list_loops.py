"""Closed list loops have no item before any reachable code can add one."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile

from test_native_exception_handlers import compare


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class UninhabitedListLoopTests(unittest.TestCase):
    def compare_acl(self, source):
        with tempfile.TemporaryDirectory(prefix='pytors-empty-list-loop-') as directory:
            cwd = Path(directory)
            script = cwd / 'main.py'
            script.write_text(source)
            vendor = Path(__file__).resolve().parents[1] / 'py2fastrust/vendor/ac_library_python'
            expected = subprocess.run([sys.executable, '-S', str(script)],
                                      env={**os.environ, 'PYTHONPATH': str(vendor)},
                                      capture_output=True, text=True, timeout=15, check=True)
            for integer in ('i64', 'i128', 'bigint'):
                with self.subTest(integer=integer):
                    options = TranspileOptions(filename=str(script), integer=integer, arithmetic='python', license='none')
                    result = transpile(source, options)
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertEqual(result.backend, 'native')
                    rust = script.with_suffix('.rs')
                    rust.write_text(result.rust_source)
                    binary = cwd / 'main'
                    built = subprocess.run(['rustc', '--edition=2021', '-O', str(rust), '-o', str(binary)],
                                           capture_output=True, text=True, timeout=180)
                    self.assertEqual(built.returncode, 0, built.stderr)
                    self.assertNotIn('warning', built.stderr)
                    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
                    self.assertEqual((actual.returncode, actual.stdout, actual.stderr),
                                     (expected.returncode, expected.stdout, expected.stderr))

    def test_acl_empty_flow_and_slope(self):
        for operation in ('flow', 'slope'):
            with self.subTest(operation=operation):
                self.compare_acl(f'from atcoder.mincostflow import MCFGraph\nprint(MCFGraph(2).{operation}(0,1))\n')

    def test_acl_positive_and_zero_limits_without_edges(self):
        self.compare_acl('''from atcoder.mincostflow import MCFGraph
graph = MCFGraph(3)
print(graph.flow(0, 2, 0), graph.flow(0, 2, 8))
print(graph.slope(0, 2, 0), graph.slope(0, 2, 8))
''')

    def test_later_edge_insertions_keep_the_real_tuple_payload(self):
        self.compare_acl('''from atcoder.mincostflow import MCFGraph
graph = MCFGraph(3)
print(graph.flow(0, 2))
graph.add_edge(0, 1, 3, 2)
graph.add_edge(1, 2, 2, 2)
print(graph.flow(0, 2, 9), graph.get_edge(0))
''')

    def test_empty_loop_preserves_iterable_and_condition_effects(self):
        compare(self, '''class Graph:
    def __init__(self):
        self.items = [[] for _ in range(1)]

    def items_at_zero(self):
        print("iterable")
        return self.items[0]

    def index(self):
        print("index")
        return 0

    def scan(self):
        pending = [None]
        for item in self.items_at_zero():
            pending[0] = 1, item.edge
        else:
            print("for else")
        while pending[self.index()] is not None:
            node, edge = pending[0]
            print(node, edge)
        else:
            print("while else")
        return pending

print(Graph().scan())
''', '')
