"""Module name writes use the linked globals namespace."""

import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_module_spec as support


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeModuleNameRebindingTests(unittest.TestCase):
    compare = support.NativeModuleSpecTests.compare

    def test_entry_name_rebinding_uses_the_original_module(self):
        self.compare({}, '''import __main__ as alias
print(__name__)
__name__ = "updated"
print(__name__, alias.__name__)
__name__ = 17
print(__name__, alias.__name__)
''')

    def test_imported_function_updates_its_defining_module(self):
        self.compare({'policy': '''def update():
    global __name__
    __name__ = "changed"

def current():
    return __name__
'''}, '''import policy
print(policy.__name__, __name__)
policy.update()
print(policy.current(), policy.__name__, __name__)
''')

    def test_definition_time_metadata_boundary_is_positioned(self):
        for definition, name in (('class C: pass', 'C'), ('def f(): pass', 'f')):
            with self.subTest(name=name):
                result = transpile('__name__ = "updated"\n' + definition + '\nprint(' + name + '.__module__)\n',
                                   TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertEqual((result.diagnostics[0].code, result.diagnostics[0].line), ('E006', 3))
