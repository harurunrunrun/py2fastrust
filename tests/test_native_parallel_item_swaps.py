"""Row swaps such as a[i], a[j] = a[j], a[i] keep the scalar backend: their value
tuple of lists is never observable, and each row keeps its shared identity."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
from py2fastrust.frontend import build_program
from py2fastrust.native_frame_selection import select_frames
import test_native_mapping_mutations as execution


SWAPS = 'rows = [[i, i + 1] for i in range(4)]\nrows[0], rows[2] = rows[2], rows[0]\nrows[1], rows[1] = rows[1], rows[1]\nprint(rows)\nx = rows[0]\nx.append(5)\nprint(rows, x is rows[0])\ndef swap(m, i, j):\n    m[i], m[j] = m[j], m[i]\n    m[i][0] += 100\n    return m\nprint(swap(rows, 1, 3), rows, x)\nc = [[0] * 2 for _ in range(2)]\nc[0], c[1] = c[1], c[0]\nc[0][1] = 4\nprint(c)\ng = [[1], [2], [3]]\nh = [[7]]\ng[0], h[0] = h[0], g[0]\ng[0].append(8)\nprint(g, h)\ng[2], g[0], g[1] = g[0], g[1], g[2]\nprint(g)\n'

# Name targets and mixed unpacking still need tuple storage frames.
NAMES = 'rows = [[i, i + 1] for i in range(4)]\nrows[0], rows[2] = rows[2], rows[0]\nrows[1], rows[1] = rows[1], rows[1]\nprint(rows)\nx = rows[0]\ny = [9]\nx, y = y, x\ny.append(5)\nprint(rows, x, y, y is rows[0])\np, q = rows[3], rows[3]\np.append(7)\nprint(q, p is q, rows[3])\ndef swap(m, i, j):\n    m[i], m[j] = m[j], m[i]\n    m[i][0] += 100\n    return m\nprint(swap(rows, 1, 3), rows)\na, b = [1], [2]\na, b = b, a\nb.append(3)\nprint(a, b)\nc = [[0] * 2 for _ in range(2)]\nc[0], c[1] = c[1], c[0]\nc[0][1] = 4\nprint(c)\nk = 0\nrows[k], k = [42], 2\nprint(rows, k)\n'


def reasons(source):
    return select_frames(build_program(source, 'probe.py').main, integer='i64').reasons


class ParallelItemSwapSelection(unittest.TestCase):
    def test_item_swaps_need_no_tuple_storage(self):
        self.assertNotIn('shared mutable tuple storage', reasons(SWAPS))
        result = transpile(SWAPS, TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('ClassScope', result.rust_source)

    def test_other_list_tuples_keep_frames(self):
        for source in (NAMES, 'r=[[1],[2]]\nt=r[0],r[1]\nprint(t)\n',
                       'r=[[1],[2]]\nr[0],r[1]=r[1],[3]\nx,y=r[0],r[1]\nprint(x,y)\n'):
            with self.subTest(source=source):
                self.assertIn('shared mutable tuple storage', reasons(source))


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ParallelItemSwapExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (SWAPS, NAMES):
            with self.subTest(names=source is NAMES):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
