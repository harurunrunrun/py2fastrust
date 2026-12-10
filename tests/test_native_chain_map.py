"""Canonical ChainMap keeps dictionary precedence and layer aliasing."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class ChainMapTests(unittest.TestCase):
    def test_direct_lookup(self):
        compare(self, '''from collections import ChainMap
print(ChainMap({"a":1},{"b":2})["b"])
''', '')

    def test_layer_order_and_mutation(self):
        compare(self, '''from collections import ChainMap as Layers, OrderedDict
first = {'x': 3}
last = OrderedDict({'x': 'bottom', 'y': 'fallback'})
settings = Layers(first, last)
def read(table, key):
    return table[key]
print(read(settings, 'x'), read(settings, 'y'))
first['y'] = 5
print(read(settings, 'y'))
try:
    print(read(settings, 'z'))
except KeyError as error:
    print(str(error))
print(isinstance(settings, Layers))
''', '')

    def test_empty_default_and_truth(self):
        compare(self, '''import collections as c
config = c.ChainMap({"x": 1}, {"x": 2})
if config:
    print(config["x"], config.get("missing", -1))
print(config.get("missing"))
empty = c.ChainMap()
print(bool(empty), empty.get("missing"))
''', '')

    def test_union_of_layer_layouts(self):
        compare(self, '''from collections import ChainMap
def select(flag):
    if flag:
        return ChainMap({'x': 4})
    return ChainMap({'y': 9}, {'x': True})
print(select(True)['x'], select(False)['x'])
''', '')

    def test_other_layers_are_positioned(self):
        result = transpile(
            "from collections import ChainMap, defaultdict\n"
            "print(ChainMap(defaultdict(list))['missing'])\n",
            TranspileOptions(license='none'),
        )
        self.assertFalse(result.success)
        self.assertIn('ChainMap needs builtin dict or OrderedDict layers', result.diagnostics[0].message)
        self.assertEqual(result.diagnostics[0].line, 2)
