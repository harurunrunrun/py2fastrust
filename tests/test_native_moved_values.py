"""Lists returned in tuples, fresh list loops and borrowed bytes keep Python semantics."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


# Two plain local lists move out of the returning frame; the caller mutates
# and aliases the unpacked names, so a copy would show different output.
MOVED_RETURN = '''def tables(n):
    first = [0] * n
    second = []
    for i in range(n):
        first[i] = i * i
        second.append(-i)
    return first, second


FIRST, SECOND = tables(int(input()))


def lookup(i):
    return FIRST[(i & -i).bit_length() - 1] + SECOND[i % len(SECOND)]


def main():
    left, right = tables(5)
    left[0] = 99
    right.append(7)
    print(left, right)
    print([lookup(i) for i in range(1, 6)])
    a, b = tables(3)
    c, d = tables(3)
    a[1] = 50
    print(a, c, b, d)


main()
'''

# The same producer with observed aliases and identity tests.
MOVED_IDENTITY = MOVED_RETURN.replace('''    left[0] = 99
    right.append(7)
    print(left, right)''', '''    alias = left
    alias[0] = 99
    right.append(7)
    print(left, right, alias is left)''').replace('print(a, c, b, d)', 'print(a, c, b == d, b is d)')

# A parameter returned in a tuple stays the caller's object.
SHARED_RETURN = '''def pair(values):
    other = values[:]
    return values, other


def main():
    data = [1, 2, 3]
    same, copy = pair(data)
    same.append(4)
    copy.append(5)
    print(data, same, copy, same is data)


main()
'''

# One function mutates both a plain list and lists stored in another list.
MIXED_STORAGE = '''def double(a):
    for i in range(len(a)):
        a[i] = a[i] * 2


def blocks(values, size):
    result = []
    for start in range(0, len(values), size):
        block = values[start:start + size]
        double(block)
        result.append(block)
    return result


plain = [1, 2, 3]
double(plain)
print(plain, blocks(list(range(7)), 3))
'''

# Words are parsed from fresh slices; the slice and the source stay intact.
WORD_SLICES = '''import sys


def main():
    data = sys.stdin.buffer.read().split()
    n = int(data[0])
    head = [int(x) for x in data[1:1 + n]]
    tail = [int(x) * 2 for x in data[1 + n:]]
    pairs = [(len(x), bool(x), int(x)) for x in data[1:3]]
    for x in data[1:1 + n]:
        head.append(int(x) + len(x))
    print(n, head, tail, pairs, len(data), data[1])


main()
'''


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MovedValueTests(unittest.TestCase):
    def check(self, source, data=''):
        result = transpile(source, TranspileOptions(integer='i64', arithmetic='python', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        with tempfile.TemporaryDirectory(prefix='pytors-moved-') as directory:
            path = Path(directory) / 'main.rs'
            path.write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', str(path), '-o', str(path.with_suffix(''))],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertNotIn('warning', built.stderr)
            actual = subprocess.run([str(path.with_suffix(''))], input=data, capture_output=True, text=True, timeout=30)
        expected = subprocess.run([sys.executable, '-c', source], input=data, capture_output=True, text=True, timeout=30)
        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout), actual.stderr)
        return result.rust_source

    def test_returned_local_lists_move_with_their_identity(self):
        rust = self.check(MOVED_RETURN, '6\n')
        self.assertIn('std::mem::take', rust)

    def test_moved_lists_keep_aliases_and_identity(self):
        self.check(MOVED_IDENTITY, '6\n')

    def test_returned_parameter_lists_stay_shared(self):
        self.check(SHARED_RETURN)

    def test_one_function_accepts_plain_and_stored_lists(self):
        self.check(MIXED_STORAGE)

    def test_words_from_fresh_slices(self):
        self.check(WORD_SLICES, '3\n10 -20 30\n7 8\n')


if __name__ == '__main__':
    unittest.main()
