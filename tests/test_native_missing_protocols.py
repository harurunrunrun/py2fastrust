"""defaultdict.default_factory deletion and explicit __missing__ calls on Counter and defaultdict."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


CASES = (
    ('i64', '', 'from collections import defaultdict\n\ntable = defaultdict(list, {"A": [1]})\ndel table.default_factory\nprint(table.default_factory)\nprint(table["A"])\n'
                'try:\n    print(table["B"])\nexcept KeyError as error:\n    print(str(error))\ntable.default_factory = list\nprint(table["C"], dict(table))\n'),
    ('i64', '', 'from collections import Counter\nbins=Counter({"A":2})\nprint(bins.__missing__("A"),bins["A"],bins.__missing__("Z"),len(bins))\n'),
    ('bigint', '', 'from collections import defaultdict\nstock = defaultdict(list)\nslot = stock.__missing__("A")\nslot.append(1)\nprint(stock["A"])\n'
                   'stock["B"].append(5)\nfresh = stock.__missing__("B")\nprint(fresh, dict(stock))\n'
                   'counts = defaultdict(int, {"x": 3})\nprint(counts.__missing__("x"), counts["x"], counts.__missing__("y"), dict(counts))\n'
                   'counts.default_factory = None\ntry:\n    counts.__missing__("q")\nexcept KeyError as error:\n    print("KeyError", error)\nprint(dict(counts))\n'),
)


class MissingProtocols(unittest.TestCase):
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
