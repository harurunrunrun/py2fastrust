"""Tuple + and * keep Python values, including tuples that grow in a loop."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


FIXED_AND_GROWING = '''def main():
    t = (1, "a")
    print(t * 2, 2 * t, t * 0, t * -1, () * 3, (1.5,) * 3)
    u = t + (2.5, None)
    print(u, len(u), u[2])
    a, b = (1,) + (2,)
    print(a, b)
    r = ()
    for i in range(5):
        r += (i,)
    print(r, len(r), r[-1], r[1:3], 3 in r, r == (0, 1, 2, 3, 4), r < (0, 2))
    s = ()
    for i in range(4):
        s = (i * 2,) + s
    print(s, sorted(s), sum(s), max(s))
    seen = {}
    p = ()
    for i in range(3):
        p = p + (i,)
        seen[p] = i
    print(seen)
    try:
        print((1,) + [2])
    except TypeError as e:
        print("TypeError", e)
main()
'''

# A beam of (cost, last, path) whose path grows by one item per step.
BEAM = '''def main():
    beam = [(0, -1, ())]
    for step in range(3):
        nxt = []
        for cost, last, route in beam:
            for node in range(2):
                nxt.append((cost + node, node, route))
        beam = []
        for c, node, route in nxt:
            beam.append((c, node, route + (node,)))
    print(beam[:3])
main()
'''

ERRORS = '''for a in ((1,), "s", b"b"):
    try:
        print(a + [2])
    except TypeError as e:
        print(e)
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class TupleConcatenation(unittest.TestCase):
    def compare(self, source):
        result = transpile(source, TranspileOptions(arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=30)
        with tempfile.TemporaryDirectory(prefix='pytors-tuple-concat-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertNotIn('warning', built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=30)
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)

    def test_fixed_and_growing_tuples(self):
        self.compare(FIXED_AND_GROWING)

    def test_growing_path_in_beam(self):
        self.compare(BEAM)

    def test_concatenation_errors(self):
        self.compare(ERRORS)


if __name__ == '__main__':
    unittest.main()
