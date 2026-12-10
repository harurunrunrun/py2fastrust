"""copy.copy and copy.deepcopy for builtin lists, tuples and scalars."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeCopyModuleTests(unittest.TestCase):
    def test_grids(self):
        compare(self, 'import copy\nh, w = map(int, input().split())\ng = [[0] * w for _ in range(h)]\nnew = copy.deepcopy(g)\nnew[0][0] = 1\nshallow = copy.copy(g)\nshallow[1][1] = 7\nshallow.append([9])\n'
                'print(g, new, shallow, len(g))\nrows = [list(input()) for _ in range(h)]\nsnap = copy.deepcopy(rows)\nrows[0][0] = "#"\nprint(rows, snap)\n', '2 3\nabc\ndef\n')

    def test_shared_inner_lists_stay_shared(self):
        compare(self, 'from copy import deepcopy, copy\ninner = [1, 2]\nouter = [inner, inner, [3]]\nd = deepcopy(outer)\nd[0].append(5)\nprint(outer, d, d[0] is d[1], d[0] is inner)\n'
                'pairs = [(1, "a"), (2, "b")]\nq = deepcopy(pairs)\nprint(q == pairs, q is pairs)\nprint(deepcopy(5), copy("text"), deepcopy((1, (2, 3))))\n', '')

    def test_packed_array_methods_and_module_copy(self):
        compare(self, """from array import array
from copy import copy, deepcopy

source = array('i', [2])
first = copy(source)
second = deepcopy(source)
third = source.__copy__()

def memo():
    print("memo argument")
    return {}

fourth = source.__deepcopy__(memo())
first.append(5)
second[0] = -2
third.append(7)
fourth.append(9)
print(source, first, second, third, fourth)
print(source is first, fourth is second)
empty = array('i')
copied_empty = copy(empty)
copied_empty.append(1)
print(empty, copied_empty, empty is copied_empty)

for code in [0, 1]:
    try:
        if code == 0:
            source.__copy__(memo())
        else:
            source.__deepcopy__()
    except TypeError as error:
        print(str(error))
try:
    source.__deepcopy__(memo=memo())
except TypeError as error:
    print(str(error))

selected = array('i', [1]) if int(input()) else array('H', [2])
copied = copy(selected)
copied.extend([4])
print(selected, copied)
""", "0\n")

    def test_nested_array_deepcopy_preserves_shared_references(self):
        compare(self, """from array import array
from copy import copy, deepcopy

row = array('b', [-7])
pair = (row, [row], row)
shallow = copy(pair)
snapshot = deepcopy(pair)
snapshot[0].append(-4)
print(pair, snapshot)
print(shallow[0] is row, snapshot[0] is row, snapshot[0] is snapshot[2])
print(snapshot[0] is snapshot[1][0])
mixed = [row, 2, row]
copied_mixed, copied_row = deepcopy((mixed, row))
copied_row.append(-1)
print(mixed, copied_mixed)

words = array('w', 'abc')
copied_words = deepcopy(words)
copied_words.append('z')
print(words.tounicode(), copied_words.tounicode())

floats = array('d', [-0.0, float('nan')])
copied_floats = deepcopy(floats)
print(copied_floats.tobytes() == floats.tobytes())
""", "")

    def test_unsupported_values_are_positioned(self):
        result = transpile('import copy\nclass Item: pass\nclass Box:\n    def __init__(self): self.item = Item()\nprint(copy.deepcopy(Box()))\n',
                           TranspileOptions(filename='cp.py'))
        self.assertFalse(result.success)
        self.assertIn('cp.py:5:', '\n'.join(map(str, result.diagnostics)))


if __name__ == '__main__':
    unittest.main()
