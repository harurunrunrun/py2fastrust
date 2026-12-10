"""Each repeated module function definition captures its own bindings."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare
import test_native_module_linking as linked_modules


class ModuleLoopFunctionTests(unittest.TestCase):
    def test_for_definitions_read_current_module_value(self):
        compare(self, '''for score in [7, 3]:
    def evaluate():
        return score
    print(evaluate())
''', '', integers=('i64', 'i128', 'bigint'))

    def test_while_definitions_read_current_module_value(self):
        compare(self, '''score = 7
while score > 0:
    def evaluate():
        return score
    print(evaluate())
    score -= 4
''', '', integers=('i64', 'i128', 'bigint'))

    def test_old_aliases_retain_distinct_function_identities_and_defaults(self):
        compare(self, '''def snapshot(value):
    print("snapshot", value)
    return [value]

aliases = []
for score in [7, 3]:
    def evaluate(value=score, *, seen=snapshot(score)):
        seen.append(value)
        return seen, score
    aliases.append(evaluate)

score = 17
first, second = aliases
print(first is first, first is second, second is evaluate)
print(first(), second())
print(first(11), second(13))
''', '', integers=('i64', 'i128', 'bigint'))

    def test_failing_default_preserves_previous_module_binding(self):
        compare(self, '''def setup(value):
    print("setup", value)
    if value == 2: raise ValueError("stop")
    return value

try:
    for index in range(1, 3):
        def evaluate(value=setup(index)):
            return value
except ValueError:
    print("stopped")
print(evaluate())
''', '', integers=('i64', 'i128', 'bigint'))

    def test_import_retains_the_original_publication_and_module_namespace(self):
        linked_modules.NativeLinkedModuleTests.exercise(self, {
            'main.py': '''import policy
from policy import evaluate, old
print(old(), evaluate(), old is evaluate)
policy.score = 21
print(old(), evaluate())
''',
            'policy.py': '''items = []
for score in (7, 3):
    def evaluate(value=score):
        return value, score
    items.append(evaluate)
old = items[0]
''',
        })

    def test_unreached_definition_never_captures_its_default(self):
        compare(self, '''while False:
    def evaluate(value=missing):
        return value
print("unreached")
''', '', integers=('i64', 'i128', 'bigint'))

    def test_repeated_default_reflection_names_the_missing_protocol(self):
        source = '''for score in [7, 3]:
    def evaluate(value=score):
        return value
print(evaluate.__defaults__)
'''
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertTrue(any(d.line == 4 and 'per-instance default reflection' in d.message
                            for d in result.diagnostics), result.diagnostics)
