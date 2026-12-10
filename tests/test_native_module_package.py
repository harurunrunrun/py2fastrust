"""Mutable __package__ in the fixed-name source module namespace."""

from pathlib import Path
import shutil
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_module_spec as support


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeModulePackageTests(unittest.TestCase):
    compare = support.NativeModuleSpecTests.compare

    def test_module_attribute_store_visible_in_its_own_globals(self):
        self.compare({'policy': '''def value():
    return __package__
'''}, '''import policy
import policy as alias
print(repr(policy.value()))
policy.__package__ = "updated"
print(alias.__package__, policy.value())
policy.__package__ = None
print(alias.__package__ is None, policy.value() is None)
''')

    def test_entry_slot_and_imported_function_global_write(self):
        self.compare({'policy': '''def update():
    global __package__
    __package__ = "changed"
'''}, '''import policy
print(__package__ is None)
__package__ = "entry"
policy.update()
print(__package__, policy.__package__)
''')

    def test_dynamic_relative_import_origin_is_positioned(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / 'policy'
            package.mkdir()
            (package / '__init__.py').write_text('def child_value():\n    from . import child\n    return child.value\n')
            (package / 'child.py').write_text('value = 3\n')
            source = 'import policy\npolicy.__package__ = "alternate"\n'
            result = transpile(source, TranspileOptions(filename=str(root / 'solver.py'), license='none'))
            self.assertFalse(result.success)
            self.assertEqual((result.diagnostics[0].code, result.diagnostics[0].line), ('E006', 2))
            self.assertIn('relative imports', result.diagnostics[0].message)
