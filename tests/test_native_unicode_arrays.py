"""array('w'): Py_UCS4 storage read as one-character str, str initializers, tounicode/fromunicode and errors."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


def guarded(*lines):
    handlers = ''.join('except ' + name + ' as error:\n    print("' + name + '", error)\n'
                       for name in ('TypeError', 'ValueError', 'UnicodeDecodeError', 'IndexError', 'NotImplementedError'))
    return ''.join('try:\n    print(' + line + ')\n' + handlers for line in lines)


CASES = (
    ('i64', '', 'from array import array\nprint(array("w","北🙂南").tounicode())\n'),
    ('bigint', '', 'from array import array\nprint(array("w","北🙂南").tounicode())\n'),
    ('i64', '', 'from array import array\na=array("w")\nprint(a, len(a), a.typecode, a.itemsize)\nb=array("w","a\\"b\'")\nprint(b, str(b), [b])\n'
                'b.append("z");b.insert(0,"q");b.fromunicode("北🙂");print(b, b.tolist(), b.pop(), b.pop(0), b)\n'
                'for ch in b:print(ch, end="|")\nprint()\nprint(b[1], b[-1], b.count("a"), b.index("b"), b.count(1))\nb[0]="Z";b.remove("b");print(b, b.tounicode())\n'),
    ('i64', '', 'from array import array\na=array("w",["x","y"]);b=array("w",a);c=array("w",iter("uv"))\nprint(a,b,c,a==b,a<c,a+c,a*2,a==array("i",[1]))\n'
                'print(array("w","北🙂").tobytes())\nd=array("w");d.frombytes(b"a\\x00\\x00\\x00");print(d)\n'),
    ('i64', '', 'from array import array\na=array("w","ab")\n' + guarded('array("w",[1])', 'array("w",["ab"])', 'a.append(5)',
                'array("i",[1]).tounicode()', 'array("i",[1]).fromunicode("a")', 'a.fromunicode(1)', 'array("i",a)', 'a.index("z")')
                + 'try:\n    a[0]="zz"\nexcept TypeError as error:\n    print("TypeError", error)\nprint(a)\n'),
    ('i64', '', 'from array import array\nb=array("w",b"\\xff\\xff\\xff\\xff")\n' + guarded('len(b)', 'b[0]', 'b.tounicode()', 'b', 'b.tolist()')
                + 'a=array("w","ab")\na.byteswap()\n' + guarded('a[1]')),
)


class UnicodeArrays(unittest.TestCase):
    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_cases(self):
        for index, (integer, stdin, source) in enumerate(CASES):
            with self.subTest(index=index):
                expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60)
                result = transpile(source, TranspileOptions(license='none', integer=integer, string_mode='unicode'))
                self.assertTrue(result.success, result.diagnostics)
                directory = Path(tempfile.mkdtemp())
                try:
                    (directory / 'main.rs').write_text(result.rust_source)
                    built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                           capture_output=True, text=True, timeout=600)
                    self.assertEqual(built.returncode, 0, built.stderr[-3000:])
                    actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60)
                finally:
                    shutil.rmtree(directory)
                self.assertEqual(actual.stdout, expected.stdout)


if __name__ == '__main__':
    unittest.main()
