"""CPython 3.14 module annotation metadata is observable through globals()."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare
from tests import test_native_module_linking as linked


class NativeModuleAnnotationPresenceTests(unittest.TestCase):
    def test_unconditional_prologue_precedes_unreached_annotation(self):
        compare(self, """print('__annotate__' in globals(), '__annotations__' in globals())
if False:
    missing: Missing
    score: int = 7
    unbound: Missing
print('__annotate__' in globals(), '__conditional_annotations__' in globals())
print('missing' in globals(), 'unbound' in globals(), 'score' in globals())
""", "")

    def test_future_annotations_use_the_eager_dictionary_presence(self):
        compare(self, """from __future__ import annotations
print('__annotate__' in globals(), '__annotations__' in globals())
if False:
    score: Missing
print('__annotate__' in globals(), '__conditional_annotations__' in globals())
""", "")

    def test_literal_exec_publishes_only_when_executed(self):
        source = """print('__annotate__' in globals(), '__annotations__' in globals())
if int(input()):
    exec('score: Missing')
print('__annotate__' in globals(), '__annotations__' in globals())
"""
        compare(self, source, "1\n")
        compare(self, "from __future__ import annotations\n" + source, "1\n")

    def test_non_simple_and_function_annotations_do_not_define_annotate(self):
        compare(self, """def score(value: Missing):
    local: Missing
    return value
(other): Missing
print(score(7), '__annotate__' in globals(), '__conditional_annotations__' in globals())
""", "")

    def test_linked_modules_define_only_their_own_metadata(self):
        linked.NativeLinkedModuleTests.exercise(self, {
            "main.py": """import registered
import empty
print('__annotate__' in globals(), registered.observed, empty.observed)
""",
            "registered.py": """observed = '__annotate__' in globals()
if False:
    missing: Missing
""",
            "empty.py": "observed = '__annotate__' in globals()\n",
        })

    def test_metadata_object_read_stays_positioned(self):
        source = "exec('score: Missing')\nprint(globals()['__annotate__'])\n"
        result = transpile(source, TranspileOptions(filename="annotation.py"))
        self.assertFalse(result.success)
        self.assertTrue(any(diagnostic.line == 2 and 'annotation' in diagnostic.message
                            for diagnostic in result.diagnostics), result.diagnostics)
