"""Source __index__ callbacks for typed builtin list item reads."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeSourceListIndexTests(unittest.TestCase):
    def test_direct_inherited_and_mixed_key_types(self):
        compare(self, '''class Position:
    def __index__(self):
        return 1

class Inherited(Position):
    pass

def choose(values, key):
    return values[key]

print([3, 7][Position()])
for flag in [True, False]:
    key = Inherited() if flag else -1
    print(choose([3, 7, 9], key))
''', '')

    def test_receiver_is_captured_before_index_effects(self):
        compare(self, '''original = [5, 7]
current = original

class Key:
    def __index__(self):
        global current
        print("index")
        current.append(9)
        current = [100]
        return -1

def values():
    print("owner")
    return current

def key():
    print("key")
    return Key()

print(values()[key()], current, original)
''', '')

    def test_callback_and_return_type_errors(self):
        compare(self, '''class Invalid:
    def __index__(self):
        return "bad"

class Failing:
    def __index__(self):
        raise IndexError("from callback")

class Missing:
    def __index__(self):
        return -3

try:
    print([1, 2][Invalid()])
except TypeError as error:
    print(error)
try:
    print([1, 2][Failing()])
except IndexError as error:
    print(error)
try:
    print([1, 2][Missing()])
except IndexError as error:
    print(error)
''', '')

    def test_pointer_size_error_names_the_source_index(self):
        compare(self, '''class HugeIndex:
    def __index__(self):
        return 2**100

try:
    print([1, 2][HugeIndex()])
except IndexError as error:
    print(error)
''', '', integers=('i128', 'bigint'))

    def test_unsupported_consumers_preserve_a_specific_diagnostic(self):
        definitions = 'class Key:\n    def __index__(self):\n        return 1\n'
        for expression in ('print(int(Key()))', 'print(float(Key()))', 'print(b"a" * Key())',
                           'print(bytearray(Key()))', 'print("%d" % Key())', 'values=[1]; values[Key()]=2'):
            with self.subTest(expression=expression):
                result = transpile(definitions + expression, TranspileOptions(filename='protocol.py', license='none'))
                self.assertFalse(result.success)
                diagnostic, = result.diagnostics
                self.assertEqual((diagnostic.code, diagnostic.line), ('E006', 4))
                self.assertIn('__index__', diagnostic.message)
