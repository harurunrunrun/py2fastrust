"""itertools.groupby with a noncallable key: constructing it never calls the key, so no key values exist."""
import unittest

from py2fastrust import TranspileOptions, transpile
from native_boundaries import converted_or_positioned, positioned_or_converted


class GroupbyNoncallableKey(unittest.TestCase):
    def test_construction_without_pull(self):
        self.assertTrue(converted_or_positioned(self, "from itertools import groupby\ng=groupby([1],key=7)\nprint('constructed')\n"))

    def test_pull_reports_or_matches(self):
        source = "from itertools import groupby\ng=groupby([1],key=7)\nprint('constructed')\ntry:\n    print(list(g))\nexcept TypeError as error:\n    print(error)\n"
        result = transpile(source, TranspileOptions(license='none'))
        if not positioned_or_converted(self, source, result):
            self.assertEqual(result.diagnostics[0].code, 'E006')
            self.assertIsNotNone(result.diagnostics[0].line)


if __name__ == '__main__':
    unittest.main()
