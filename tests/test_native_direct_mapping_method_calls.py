"""Direct d.get(...) / d.setdefault(...) calls do not allocate a bound-method object."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare

SOURCE = ('d = {}\nfor i in range(int(input())):\n    k = i * 7 % 11\n    d[k] = d.get(k, 0) + i\n    d.setdefault(-k, []).append(i)\n'
          'print(sorted(d.items(), key=lambda kv: kv[0]))\nf = d.get\nprint(f(3), f(99, "none"))\n')


class NativeDirectMappingMethodTests(unittest.TestCase):
    def test_output(self):
        compare(self, SOURCE.replace('d[k] = d.get(k, 0) + i\n    d.setdefault(-k, []).append(i)\n', 'd[k] = d.get(k, 0) + i\n'), '30\n')
        compare(self, 'g = {}\nfor i in range(5):\n    g.setdefault(i % 2, []).append(i)\nprint(g, g.get(0), g.get(7))\n', '')

    def test_direct_calls_build_the_method_by_value(self):
        source = 'd = {}\nfor i in range(10):\n    d[i % 3] = d.get(i % 3, 0) + 1\nprint(d)\n'
        result = transpile(source, TranspileOptions(filename='direct.py', license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('Rc::new(NativeMappingMethod', result.rust_source)

    def test_empty_defaults_can_be_deferred_without_skipping_source_calls(self):
        source = """d = {}
for key, item in [(1, 7), (1, 9), (2, 8)]:
    d.setdefault(key, set()).add(item)
alias = d[1]
alias.add(11)
print(sorted(d[1]), sorted(d[2]), list(d))
"""
        result = transpile(source, TranspileOptions(filename='direct.py', license='none', compact=False))
        self.assertTrue(result.success, result.diagnostics)
        self.assertIn('.set_default_with(', result.rust_source)
        compare(self, source, '')
        compare(self, """def eager():
    print("called")
    return [5]

d = {1: [3]}
print(d.setdefault(1, eager()), d.setdefault(2, eager()), d)
""", '')


if __name__ == '__main__':
    unittest.main()
