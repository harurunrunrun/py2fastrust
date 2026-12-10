"""printf-style formatting of literal format strings."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


CASES = {
    'directives_flags_and_precision': ('v = 42\nw = 2.5\nprint("%d %x %.3f %s" % (v, v, w, "ok"))\nprint("%5d|%-3s|%05.1f|%+d|% d|%#x|%#o|%X" % (v, "a", w, v, v, 255, 8, 255))\nprint("%s and %r" % ("x", "y"))\nprint("%d%%" % 50)\nprint("%.2e %g %G" % (12345.678, 0.0001, 1e20))\nprint("%d" % 3.9, "%i" % -2.5, "%s" % [1, 2], "%s" % True, "%d" % True)\nprint("%.2s|%10.3s|" % ("abcdef", "xyz123"))\nprint("total: %d" % (7,))\nn = 3\nprint("Case #%d: %s" % (n, "yes"))\n', ''),
    'argument_and_type_errors': ('for operand in [7, "x", 2.5]:\n    try:\n        print("%x" % operand)\n    except TypeError:\n        print("type", operand)\ntry:\n    print("%d %d" % (1,))\nexcept TypeError:\n    print("few")\ntry:\n    print("%d" % (1, 2))\nexcept TypeError:\n    print("many")\nprint("%s" % 2.5, "%d" % "x")\n', ''),
    'characters': ('print("%c%c%c" % (72, "i", True))\nprint("[%3c|%-3c|%.0c|%05c]" % (65, "b", 0x263A, "z"))\nfor operand in [-1, 0x110000, "xy", 1.5, None]:\n    try:\n        print("%c" % operand)\n    except TypeError as error:\n        print("TypeError", error)\n    except OverflowError as error:\n        print("OverflowError", error)\nprint("%c" % 10**30)\n', ''),
    'integer_precision': ('for v in (4, -4, 0, 12345):\n    print("%.3d|%5.3d|%-6.3d|%05.3d|%+.3d|%#.4x|%#08.4x|%.0d|%.3o|% .2d|%.2X" % (v, v, v, v, v, v, v, v, v, v, v))\nprint("%.3d %.3i %.2u" % (2.7, True, 10**15))\n', ''),
    'variable_length_tuples': ('e = [1, 2, 3, 4]\nprint("%d %d %d %d" % tuple(e))\nt = tuple(x * 2 for x in e)\nprint("%d-%d-%d-%d" % t)\ntry:\n    print("%d %d" % tuple(e))\nexcept TypeError as error:\n    print("TypeError", error)\ntry:\n    print("%d %d %d %d %d" % tuple(e))\nexcept TypeError as error:\n    print("TypeError", error)\na = tuple(["a"])\ntry:\n    print("%d %s" % a)\nexcept TypeError as error:\n    print("TypeError", error)\n', ''),
}


class NativePercentFormatTests(unittest.TestCase):
    def test_variable_length_tuples(self):
        compare(self, *CASES['variable_length_tuples'])

    def test_directives_flags_and_precision(self):
        compare(self, *CASES['directives_flags_and_precision'])

    def test_argument_and_type_errors(self):
        compare(self, *CASES['argument_and_type_errors'])

    def test_characters(self):
        compare(self, *CASES['characters'])

    def test_integer_precision(self):
        compare(self, *CASES['integer_precision'])

    def test_named_dictionary_directives(self):
        compare(self, '''data = {'score': 7, '(rank)': 2, '': 5}
print("%(score)s:%(score)04d%%" % data)
print("%((rank))d:%()d" % data)
print("%s:%(score)d" % data)
try:
    print("%(score)d:%s" % data)
except TypeError as error:
    print(str(error))
try:
    print("%(missing)d" % {})
except KeyError as error:
    print(str(error))
try:
    print("%(score)d:%(missing)d" % {'score': 'invalid'})
except TypeError as error:
    print(str(error))
''', '')

    def test_positional_errors_follow_directive_order(self):
        compare(self, '''class Score:
    def __str__(self):
        print("formatting")
        return "score"
def operand(value):
    print("operand", value)
    return value
try:
    print("%d %d" % ("bad",))
except TypeError as error:
    print(str(error))
try:
    print("%d" % ("bad", operand(3)))
except TypeError as error:
    print(str(error))
try:
    print("%s %d" % (Score(),))
except TypeError as error:
    print(str(error))
try:
    print("%s" % (Score(), 2))
except TypeError as error:
    print(str(error))
try:
    print("no directives" % operand(1))
except TypeError as error:
    print(str(error))
try:
    print("%d" % tuple(input().split()))
except TypeError as error:
    print(str(error))
''', '\n')

    def test_ignored_length_modifiers(self):
        compare(self, '''print("%ld:%hd:%Ld" % (7, 8, 9))
print("%#06lx:%+.2hf:%.1Lg" % (16, 3.25, 8.5))
print("%hs/%lc/%Lr" % ("value", 65, "data"))
print(b"%ld:%.1Lf" % (12, 1.5))
print("%(score)04ld" % {"score": 7})
''', '')

    def test_starred_integer_dimensions_keep_sign_prefix_and_direction(self):
        compare(self, '''from enum import IntEnum
class Field(IntEnum):
    WIDTH = 7
    PRECISION = 4
print("%0*x" % (5, 31), "%.*x" % (5, 31))
print("%#0*.*x|%#0*.*X|%+0*.*d|%#*.3o" % (-9, 6, -31, 9, 5, 31, 8, -2, -31, 8, 31))
print("%0*x|%.*x|%*d" % (Field.WIDTH, 31, Field.PRECISION, 31, True, 2.9))
print("%*.*x:%d" % tuple([8, 3, 31, 5]))
print(b"%#0*.*x:%.*d" % (9, 4, -31, 3, 7))
for width in (-8, 0, 8):
    for precision in (-2, 0, 6):
        print("[%+0*.*d|%#*.*o]" % (width, precision, -17, width, precision, 0))
''', '')

    def test_starred_operands_are_checked_in_directive_order(self):
        compare(self, '''class Index:
    def __index__(self):
        print("unexpected index callback")
        return 5

def observe(label, value):
    print("evaluated", label)
    return value

try:
    print("%*.*x" % (observe("width", "no"), observe("precision", 2), observe("value", 4)))
except TypeError as error:
    print(error)
try:
    print("%*.*x" % (5, Index()))
except TypeError as error:
    print(error)
try:
    print("%*.*x" % tuple([3]))
except TypeError as error:
    print(error)
try:
    print("%*x" % (3, "no", 7))
except TypeError as error:
    print(error)
try:
    print(b"%*x" % (3, 4, 5))
except TypeError as error:
    print(error)
try:
    print("%(k)*x" % {"k": 1})
except TypeError as error:
    print(error)
try:
    print("%(k)*x" % {"k": (2, 3)})
except TypeError as error:
    print(error)
try:
    print("%(k)*x" % {})
except KeyError as error:
    print(error)
''', '')

    def test_starred_dimension_overflow_precedes_value_validation(self):
        compare(self, '''for precision in (-2147483649, 2147483648):
    try:
        print("%.*x" % (precision, "no"))
    except OverflowError as error:
        print(error)
print("%*x" % (-9223372036854775808, 31))
try:
    print("%*x" % (9223372036854775807, 31))
except MemoryError:
    print("width allocation failed")
try:
    print("%9999999999999999999999.*x" % ("no", "no"))
except ValueError as error:
    print(error)
try:
    print("%*.99999999999999x" % ("no", "no"))
except TypeError as error:
    print(error)
try:
    print("%*.99999999999999x" % (4, "no"))
except ValueError as error:
    print(error)
''', '')
        compare(self, '''try:
    print("%*x" % (1 << 90, 'no'))
except OverflowError as error:
    print(error)
''', '', integers=('i128','bigint'))

    def test_unimplemented_directives_are_positioned(self):
        for source in ('print("%*s" % (3, "x"))\n', 'print("%(a)s" % [1])\n'):
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(filename='percent.py'))
                self.assertFalse(result.success)
                text = '\n'.join(map(str, result.diagnostics))
                self.assertIn('printf-style format', text)
                self.assertIn('percent.py:1:7:', text)
