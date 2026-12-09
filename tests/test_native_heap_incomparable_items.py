"""heapq over instances without rich comparisons: only a comparison that runs raises do_richcompare's TypeError."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from heapq import heappush_max\nclass Route: pass\ncandidate=Route()\nheap=[candidate]\nheap.clear()\nheappush_max(heap,candidate)\nprint(len(heap),heap[0] is candidate)\n'),
    ('bigint', '', 'from heapq import heappop_max\nclass Route: pass\ncandidate=Route()\nheap=[candidate]\nprint(heappop_max(heap) is candidate,len(heap))\n'),
    ('i64', '', 'from heapq import heappushpop_max\nclass Route: pass\ncandidate=Route()\nheap=[candidate]\nheap.clear()\nprint(heappushpop_max(heap,candidate) is candidate,len(heap))\n'),
    ('bigint', '', 'from heapq import heappushpop\nclass Route: pass\ncandidate=Route()\nheap=[candidate]\nheap.clear()\nprint(heappushpop(heap,candidate) is candidate,len(heap))\n'),
    ('i64', '', 'from heapq import heappush\nclass Route: pass\nheap=[]\nheappush(heap,Route())\ntry:\n    heappush(heap,Route())\nexcept TypeError as error:\n    print(error)\nprint(len(heap))\n'),
)


class IncomparableHeapItems(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
