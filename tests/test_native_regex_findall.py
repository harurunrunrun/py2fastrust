"""Native findall preserves greedy matches, text boundaries, and aliases."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeRegexFindallTests(unittest.TestCase):
    def test_report_and_greedy_scanning(self):
        compare(self, r'''import re
from re import findall as search

print(re.findall(r"[0-9]+", "R07 C20"))
text = input()
print(search(r"a+ab", text))
print(search(r"a*", text))
print(search(pattern=r"[^b]{0,3}b?", string=text))
print(search(r"", text))
print(search(r"[a-c]{2,4}", text))
print(search(r"a{0}b?", text))
print(search(r"(?s)..+b", text))
print(search(r"(?s).a", text))
print(search(r"\w+", text))
print(search(r"\d+", text, flags=256))
print(search(r"[\s.]", "\x1c \t.", flags=256))
print(search(r"[\s.]", "\x1c \t."))
''', 'caaaabcaabz aaab 10\n')

    def test_unicode_categories_and_character_boundaries(self):
        compare(self, r'''# pytors: --string-mode unicode
from re import findall

text = "猫١²\u2003 café\n猫٣."
print(findall(r"\w+", text))
print(findall(r"\d+", text))
print(findall(r"\s+", text))
print(findall(r"\W+", text))
print(findall(r"[犬-猫]?\d", text))
print(findall(r"(?a)[\w.]+", text))
print(findall(r"(?s).", text))
''', '', integers=('i64',))

    def test_unsupported_pattern_and_flags_diagnostics(self):
        cases = (
            ('re.findall(input(), "text")', 'literal str pattern'),
            ('re.findall(b"x", b"x")', 'literal str pattern'),
            ('re.findall("x", b"x")', 'proved str search text'),
            ('re.findall("(x)", "x")', 'capturing groups'),
            ('re.findall("x|xy", "xy")', 'BRANCH'),
            ('re.findall("x+?", "x")', 'MIN_REPEAT'),
            ('re.findall("(?:xy)+", "xy")', 'one character predicate'),
            ('re.findall("[", "x")', 'invalid pattern'),
            ('re.findall("(?i)x", "X")', 'inline flags'),
            ('re.findall("x", "X", flags=2)', 'flags must be a combination'),
            ('re.findall("x", "X", 0)', 'keyword argument'),
        )
        for call, message in cases:
            with self.subTest(call=call):
                result = transpile('import re\n' + call + '\n', TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code, 'E006')
                self.assertEqual(result.diagnostics[0].line, 2)
                self.assertIn(message, result.diagnostics[0].message)


if __name__ == '__main__':
    unittest.main()
