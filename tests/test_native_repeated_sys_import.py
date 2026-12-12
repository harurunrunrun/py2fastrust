"""A repeated ``import sys`` after other statements rebinds the same module (#609)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''import sys
input = sys.stdin.buffer.readline
import sys
print(len(input()))
print(sys.stdin.readline().strip())
def f():
    import sys
    return sys.maxsize > 0
print(f())
'''


class RepeatedSysImportTests(unittest.TestCase):
    def test_reimport(self):
        compare(self, VALUES, 'abc\nxyz\n', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
