"""Bounded bytearray counts use the native byte-pattern search."""
import unittest

from test_native_exception_handlers import compare


class BytearrayCountTests(unittest.TestCase):
    def test_integer_buffer_and_empty_patterns(self):
        compare(self, '''from array import array
data = bytearray(b'..#...')
print(bytearray(b'..#').count(b'.'), data.count(46))
print(data.count(bytearray(b'..')), data.count(data), data.count(array('B', [46])))
print(data.count(b'.', -3, None), data.count(46, True, 3))
print(data.count(b'', 2, -1), data.count(b'', 10), data.count(b'', 3, 2))
print(bytearray(b'\\x00\\x00.\\x00\\x00').count(array('H', [0])))
''', '')

    def test_retained_receivers_argument_effects_and_errors(self):
        compare(self, '''data = bytearray(b'..#')
current = data
saved = data.count
descriptor = bytearray.count

def change():
    global current
    current = bytearray(b'xxxx')
    data.append(46)
    return b'.'

def choose(binary):
    marker = b'.' if binary else 46
    return saved(marker)

print(current.count(change()), current.count(b'x'), saved(b'.'), descriptor(data, b'.'))
print(choose(True), choose(False))
try:
    data.count(256, 'bad bound')
except TypeError as error:
    print(str(error))
try:
    data.count(256)
except ValueError as error:
    print(str(error))
try:
    data.count(None)
except TypeError as error:
    print(str(error))
try:
    data.count(sub=b'.')
except TypeError as error:
    print(str(error))
''', '')
