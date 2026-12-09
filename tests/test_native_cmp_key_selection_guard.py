"""heapq.nsmallest/nlargest with a functools.cmp_to_key key: no converter crash; a positioned E006 or a CPython-matching conversion."""
import unittest

from py2fastrust import TranspileOptions, transpile
from native_boundaries import positioned_or_converted

SOURCES = (
    'from functools import cmp_to_key\nfrom heapq import nsmallest\n\ndef compare(a, b):\n    return a - b\n\nprint(nsmallest(2, [8, 3, 5], key=cmp_to_key(compare)))\n',
    'from functools import cmp_to_key\nfrom heapq import nlargest\n\ndef compare(a, b):\n    return a - b\n\nprint(nlargest(2, [8, 3, 5], key=cmp_to_key(compare)))\n',
)


class CmpKeySelectionGuard(unittest.TestCase):
    def test_no_crash(self):
        for source in SOURCES:
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(license='none'))
                if not positioned_or_converted(self, source, result):
                    self.assertEqual(result.diagnostics[0].code, 'E006')
                    self.assertIsNotNone(result.diagnostics[0].line)


if __name__ == '__main__':
    unittest.main()
