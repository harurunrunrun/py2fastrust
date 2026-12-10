"""Captured itemgetter keys use the same typed item access as subscripting."""

import unittest

from tests import test_native_stdio as support


class CapturedItemGetterTests(unittest.TestCase):
    setUpClass = classmethod(support.NativeStdioTests.setUpClass.__func__)
    tearDownClass = classmethod(support.NativeStdioTests.tearDownClass.__func__)
    compile = support.NativeStdioTests.compile
    differential = support.NativeStdioTests.differential

    def test_runtime_index_retains_the_original_value(self):
        self.differential('''from operator import itemgetter
column = int(input())
read = itemgetter(column, 0)
column = 99
try:
    print(read([9, 4, 7]), read((5, 6, 7)), read(range(10, 13)))
except IndexError as error:
    print(error)
print(read)
''', inputs=(b'1\n', b'-2\n', b'4\n'), profiles=(False,True))

    def test_text_keys_and_error_order(self):
        self.differential('''from operator import itemgetter
read = itemgetter(input(), 'bonus')
row = {'x': 4, 'bonus': 7}
try:
    print(read(row), read)
except KeyError as error:
    print(error)
''', inputs=(b'x\n', b'missing\n'), profiles=(False,True))
