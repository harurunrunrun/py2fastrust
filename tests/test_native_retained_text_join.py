"""Saved str.join retains its separator and Python iterable consumption order."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeRetainedTextJoinTests(unittest.TestCase):
    def test_saved_separator_descriptor_and_map_callback(self):
        compare(self, '''from builtins import str as text

separator = ":"
join = separator.join
def labels():
    global separator
    separator = "/"
    return ("north", "west")

print(join(labels()), separator)
descriptor = text.join
print(descriptor("|", ["a", "b"]))
print(str.join("/", (str(i) for i in range(4))))
print(join(str(i*i) for i in range(4)))
print(list(map(":".join, [["a", "b"], ["c", "d"]])))
''', '')

    def test_receiver_validation_and_full_iterable_consumption(self):
        compare(self, '''join = ":".join

def label(value):
    print("pull", value)
    if value == 3:
        raise ValueError("late iterator")
    return value

def iterator():
    print("create")
    return map(label, [1, 2, 3])

try:
    print(join(iterator()))
except ValueError as error:
    print(error)
try:
    print(str.join(7, iterator()))
except TypeError as error:
    print(error)
try:
    print(str.join(":", iterable=iterator()))
except TypeError as error:
    print(error)
try:
    print(str.join(iterable=iterator()))
except TypeError as error:
    print(error)
try:
    print(join(iterator(), "extra"))
except TypeError as error:
    print(error)
try:
    print(join([1, "a"]))
except TypeError as error:
    print(error)
''', '', integers=('i64',))

    def test_observable_text_method_identity_has_a_positioned_diagnostic(self):
        source = 'join = ":".join\nprint(join is join)\n'
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual((result.diagnostics[0].code, result.diagnostics[0].line), ('E006', 2))
        self.assertIn('builtin method and receiver object identities', result.diagnostics[0].message)


if __name__ == '__main__':
    unittest.main()
