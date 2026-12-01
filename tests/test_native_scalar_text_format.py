"""Plain f-strings and %d/%i/%s printf formats over integers, booleans and
text stay on the scalar path and render exactly as CPython; other formats and
operands keep the frame path."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


PLAIN = '''def show(n):
    print('call', n)
    return n
name = 'xé'
out = []
for i in range(-3, 4):
    out.append('%d %i %s|%%|%s' % (i, i * 7, name, i > 0))
    out.append(f'{i}:{name}{i * i}{i == 1}%')
    out.append('[%s]' % name)
    out.append('%d' % (i < 0))
out.append(f'{show(1)}-{show(2)}' + '%s/%s' % (show(3), show(4)))
out.append(f'')
out.append('%%' % ())
out.append(f'{-9223372036854775807 - 1}|{9223372036854775807}')
print('\\n'.join(out))
print(f'{len(out)} lines', '%d%d' % (1, 2))
'''

FRAMED = (
    "print('%5d|%-3s|%x' % (3, 'a', 255))\n",
    "print(f'{3.5}|{7:>4}|{\"q\"!r}')\n",
    "items = [1, 2]\nprint(f'{items}', '%s' % (items,))\n",
    "try:\n    print('%d' % 'x')\nexcept TypeError as error:\n    print(error)\n",
    "try:\n    print('%d %d' % (1,))\nexcept TypeError as error:\n    print(error)\n",
)


class ScalarTextFormatSelection(unittest.TestCase):
    def test_plain_formats_use_the_scalar_path(self):
        for integer in ('i64', 'i128'):
            with self.subTest(integer=integer):
                result = transpile(PLAIN, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                self.assertTrue(result.success, result.diagnostics)
                self.assertNotIn('ClassScope', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ScalarTextFormatExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (PLAIN, *FRAMED):
            with self.subTest(source=source):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
