"""Optional imports follow runtime control flow and preserve lexical bindings."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


FALLBACK = '''def initial():
    print("fallback default")
    return 1

try:
    from uninstalled_pytors_optional_optimizer import estimate
    print("import finished")
except ImportError as error:
    print(error)

    def estimate(value, offset=initial()):
        return value + offset
else:
    print("import succeeded")
finally:
    print("finally")

print(estimate(3))
'''


GUARDS = '''from __future__ import annotations
from typing import TYPE_CHECKING as checking

if False:
    from uninstalled_pytors_dead_module import *

if checking:
    from uninstalled_pytors_typing_module import Weight

def estimate(value: Weight):
    return value + 1

print(estimate(3))

TYPE_CHECKING = True
try:
    if TYPE_CHECKING:
        import uninstalled_pytors_shadowed_guard.submodule
except ModuleNotFoundError as error:
    print(error)
'''


class NativeOptionalImportsTests(unittest.TestCase):
    def test_caught_missing_import_and_callable_fallback(self):
        compare(self, FALLBACK, '', integers=('i64', 'bigint'))

    def test_dead_and_runtime_guards(self):
        compare(self, GUARDS, '', integers=('i64', 'bigint'))

    def test_unconditional_missing_import_keeps_position(self):
        result = transpile('import uninstalled_pytors_unguarded_module\n')
        self.assertFalse(result.success)
        self.assertEqual((result.diagnostics[0].code, result.diagnostics[0].line), ('E003', 1))
