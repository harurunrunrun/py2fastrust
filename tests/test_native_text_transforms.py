"""str padding, affix removal and ASCII case transforms compared with CPython."""
import unittest

from test_native_exception_handlers import compare


class NativeTextTransformTests(unittest.TestCase):
    def test_padding(self):
        compare(self, 'for s in ["", "a", "ab", "abc", "-42", "+7", "x-1", "hello"]:\n'
                '    print(repr(s.ljust(4)), repr(s.rjust(5, "*")), repr(s.center(6, "-")), repr(s.center(5)), repr(s.zfill(4)), repr(s.zfill(0)), repr(s.ljust(-3)))\n'
                'n = int(input())\nprint(str(n).zfill(8), str(-n).zfill(8), "|" + "abc".center(n) + "|", "ab".center(n, "="))\n'
                'for width in range(7):\n    print(repr("abc".center(width, ".")), repr("ab".center(width, ".")))\n', '9\n')

    def test_case_and_affixes(self):
        compare(self, 'for s in ["", "hello world", "HELLO", "hELLO wORLD", "they\'re bill\'s", "abc123def", "1st place", "a-b_c d"]:\n'
                '    print(s.swapcase(), s.capitalize(), s.title(), s.removeprefix("he"), s.removesuffix("ld"), s.removeprefix(""), s.removesuffix(s))\n'
                'line = input()\nprint(line.title(), line.capitalize(), line.swapcase())\n', 'the QUICK brown fox\n')

    def test_errors(self):
        compare(self, 'for fill in ["", "ab"]:\n    try:\n        print("a".ljust(3, fill))\n    except TypeError as error:\n        print(error)\n'
                '', '')

    def test_invalid_argument_types_raise_after_evaluation(self):
        compare(self, '''def fill():
    print('fill evaluated')
    return None
try:
    print('R'.center(None, fill()))
except TypeError as error:
    print(str(error))
try:
    print('R'.center(3, fill()))
except TypeError as error:
    print(str(error))
try:
    print('R'.removeprefix(1))
except TypeError as error:
    print(str(error))
try:
    print('R'.removesuffix(None))
except TypeError as error:
    print(str(error))
''', '')

    def test_nullable_padding_and_affix_operands_keep_valid_arms(self):
        source = '''valid = int(input())
width = 3 if valid else None
affix = 'L' if valid else None
try:
    print('R'.zfill(width))
except TypeError as error:
    print(str(error))
try:
    print('R'.rjust(3, affix))
except TypeError as error:
    print(str(error))
try:
    print('LR'.removeprefix(affix))
except TypeError as error:
    print(str(error))
'''
        for stdin in ('0\n', '1\n'):
            with self.subTest(stdin=stdin):
                compare(self, source, stdin)


if __name__ == '__main__':
    unittest.main()
