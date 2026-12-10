"""Function-local class bindings retain each actual class creation."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class LocalClassTests(unittest.TestCase):
    def test_returned_class_and_instance_identity(self):
        compare(self, '''class Route:
    pass

def make():
    class Route:
        pass
    return Route, Route()

first, x = make()
second, y = make()
print(type(x).__name__, first.__qualname__, type(x) is Route)
print(first is type(x), second is type(y), first is second)
print(isinstance(x, first), isinstance(x, second))
print(issubclass(first, first), issubclass(first, second))
if isinstance(x, second):
    print('same generation')
else:
    print('distinct generation')
''', '', integers=('i64', 'bigint'))

    def test_conditional_binding_and_closure_capture(self):
        compare(self, '''def make(flag):
    if flag:
        class Entry:
            pass
    def instantiate():
        return Entry()
    return instantiate

try:
    make(False)()
except NameError:
    print('unbound')
print(type(make(True)()).__qualname__)
''', '', integers=('i64', 'bigint'))

    def test_repeated_class_statement_allocates_fresh_identity(self):
        compare(self, '''def build():
    classes = []
    for _ in range(2):
        class Entry:
            pass
        classes.append(Entry)
    return classes[0] is classes[1]

print(build())
''', '', integers=('i64', 'bigint'))

    def test_per_generation_namespace_updates_remain_positioned(self):
        cases = (
            ("def factory(n):\n    class Entry:\n        value = n\n    return Entry\nprint(factory(1))\n", 2),
            ("def factory():\n    class Entry: pass\n    return Entry\nentry = factory()\nentry.value = 2\n", 5),
        )
        for source, line in cases:
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertTrue(any(d.line == line and 'class' in d.message and 'storage' in d.message
                                    for d in result.diagnostics), result.diagnostics)
