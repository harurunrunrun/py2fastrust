"""Template string payloads and metadata from the original CPython 3.14 AST."""
import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare

METADATA = """
lane = "R"
print(t"lane={lane}".values)
pieces = []
def track(name, value):
    pieces.append(name)
    return value

route = [4]
template = t"start {track('route', route)!r:{track('width', 3)}d}{lane = }"
route.append(9)
print(pieces, template.strings, template.values)
first, second = template.interpolations
print(first.value, first.expression, first.conversion, first.format_spec)
print(second.value, second.expression, second.conversion, second.format_spec)
print(first is template.interpolations[0], first.value is route)
empty = t""
print(empty.strings, empty.values, empty.interpolations, bool(empty))
"""

ERROR_ORDER = """
def track(name, value):
    print(name)
    return value

try:
    unused = t"{track('first', 42)!s:{track('format', 5)}}{int('bad')}{track('after', 1)}"
except ValueError as exc:
    print(str(exc))
print(t"left" t"{track('joined', 2)}" t"right".strings)
"""

IDENTITY = """
def build(value):
    return t"{value}"
left = build(1)
right = build(1)
print(left is left, left == right, left is right)
print(left.interpolations[0] == right.interpolations[0],
      left.interpolations[0] is left.interpolations[0])
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeTemplateStringTests(unittest.TestCase):
    def test_values_strings_and_metadata(self):
        compare(self, METADATA, '')

    def test_evaluation_order_and_adjacent_literals(self):
        compare(self, ERROR_ORDER, '')

    def test_templates_and_interpolations_keep_identity(self):
        compare(self, IDENTITY, '')


class TemplateBoundaries(unittest.TestCase):
    def test_unsupported_template_attribute_is_positioned(self):
        result = transpile('t = t"x"\nprint(t.unknown)\n', TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 2)
        self.assertIn('unknown', result.diagnostics[0].message)


if __name__ == '__main__':
    unittest.main()
