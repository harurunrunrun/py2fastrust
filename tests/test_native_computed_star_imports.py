"""Source-computed star import names use closed ordinary Python bindings."""
from pathlib import Path
import shutil
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
import test_native_module_linking as linked_modules


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ComputedStarImportExecution(unittest.TestCase):
    exercise = linked_modules.NativeLinkedModuleTests.exercise

    def test_helper_returns_a_fresh_export_list(self):
        self.exercise({
            'main.py': 'from policy import *\nprint(score)\n',
            'policy.py': 'score = 7\ndef exports():\n    return ["score"]\n__all__ = exports()\n',
        })

    def test_locals_branches_and_original_named_argument_binding(self):
        self.exercise({
            'main.py': 'from policy import *\nprint(_seed, bonus)\n',
            'policy.py': '''_seed = 3
bonus = 8
private_name = "_seed"
def first(enabled):
    if enabled:
        names = [private_name]
    else:
        names = ["bonus"]
    return names
def combine(enabled, *, last="bonus"):
    names = first(enabled)
    return names + [last]
__all__ = combine(True, last="bonus")
print("initialized")
''',
        })

    def test_computed_package_exports_resolve_child_modules(self):
        self.exercise({
            'main.py': 'from package import *\nprint(value, child.number)\n',
            'package/__init__.py': '''value = 4
def export_names(prefix, *, extra="child"):
    return prefix + (extra,)
__all__ = export_names(("value",))
''',
            'package/child.py': 'print("child loaded")\nnumber = 6\n',
        })


class ComputedStarImportGuards(unittest.TestCase):
    def test_unproved_export_values_name_the_missing_proof(self):
        cases = (
            ('def exports(): return [input()]\n__all__=exports()\n', 'no closed source definition'),
            ('def exports(names=["score"]): return names\n__all__=exports()\nscore=2\n', 'mutable function storage'),
            ('names=["score"]\ndef exports(): return names\n__all__=exports()\nscore=2\n', 'mutable module storage'),
            ('def exports(): return ["score"]\nprint(1)\n__all__=exports()\nscore=2\n', 'earlier module statement'),
            ('def exports():\n    yield "score"\n__all__=exports()\nscore=2\n', 'constructs a generator'),
            ('def exports(): return exports()\n__all__=exports()\nscore=2\n', 'recursive'),
        )
        for source, reason in cases:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / 'policy.py').write_text(source)
                result = transpile('from policy import *\n',
                                   TranspileOptions(filename=str(root / 'main.py'), license='none'))
                self.assertFalse(result.success)
                self.assertTrue(any(item.line == 1 and '__all__' in item.message and reason in item.message
                                    for item in result.diagnostics), result.diagnostics)
