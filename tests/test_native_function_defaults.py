"""Source default reads and updates use the actual callable's native state."""

import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_module_spec as support


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeFunctionDefaultsTests(unittest.TestCase):
    compare = support.NativeModuleSpecTests.compare

    def test_positional_storage_and_omission_binding(self):
        self.compare({}, '''def score(fixed, value=3, weight=2):
    return fixed + value * weight

original = score.__defaults__
alias = score
print(original, alias.__defaults__, score(1))
alias.__defaults__ = (5, 7)
print(original, score.__defaults__, score(1), alias(1, 2))
''')

    def test_keyword_map_is_live_across_linked_calls(self):
        self.compare({'policy': '''def score(value=3, *, first=2, second=4):
    return value * (first + second)
'''}, '''from policy import score
import policy
saved = score.__kwdefaults__
print(saved, score())
saved['first'] = 7
score.__kwdefaults__['second'] = 5
print(policy.score(), score(first=1), saved)
''')

    def test_positions_missing_default_binding(self):
        for action in ('score.__defaults__ = ()', 'score.__kwdefaults__.clear()',
                       'remove = score.__kwdefaults__.pop\nremove("weight")',
                       'del score.__kwdefaults__["weight"]'):
            with self.subTest(action=action):
                source = 'def score(value=3, *, weight=2):\n    return value * weight\n' + action + '\nprint(score())\n'
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code, 'E006')
                self.assertIn('binding', result.diagnostics[0].message)

    def test_no_defaults_have_none_metadata(self):
        self.compare({}, '''def identity(value):
    return value

print(identity.__defaults__, identity.__kwdefaults__, identity(7))
''')
        result = transpile('def identity(value): return value\nidentity.__defaults__ = ()\n')
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].code, 'E006')
