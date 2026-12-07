"""None | int and None | str keys in dicts and sets keep CPython hashes and order."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


KEYS = '''def main():
    s = set()
    d = {}
    for it in range(12):
        o = it * 7 % 5 if it % 3 else None
        s.add(o)
        d[o] = d.get(o, 0) + it
    print(s, d, None in s, 3 in s, 9 in s, len(s))
    s.discard(None)
    print(sorted(s), list(d), d[None])
    names = {None, "a", "b"}
    names.add(None if len(s) > 9 else "c")
    print(names == {None, "a", "b", "c"}, len(names), sorted(x for x in names if x))
    t = {1, 5}
    t.add(None if len(t) == 2 else 3)
    try:
        print(sorted(t))
    except TypeError as e:
        print("TypeError", e)
main()
'''

# A fixed tuple joins a local that also holds a growing tuple and an int.
GROWING = '''def main():
    beam = [(0, 5, ())]
    for step in range(4):
        nxt = []
        for cost, last, route in beam:
            for k in range(2):
                nxt.append((cost + k, k, route))
        newbeam = []
        for c2, node, route in nxt[:3]:
            newbeam.append((c2, node, route + (node,)))
        beam = newbeam
    route = 0
    print(beam, route)
main()
'''


class OptionalKeys(unittest.TestCase):
    def compare(self, source):
        result = transpile(source, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)

    def test_optional_keys(self):
        self.compare(KEYS)

    def test_fixed_tuple_into_variable_tuple_union(self):
        self.compare(GROWING)


if __name__ == '__main__':
    unittest.main()
