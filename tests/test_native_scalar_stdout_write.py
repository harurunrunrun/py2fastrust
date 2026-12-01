"""sys.stdout.write statements with a text argument stay on the scalar path and
keep their order with print; other stdout uses keep the linked path."""
import shutil
import unittest

from py2fastrust import transpile, TranspileOptions
import test_native_mapping_mutations as execution


PLAIN = '''import sys
def emit(values):
    sys.stdout.write(' '.join(map(str, values)) + '\\n')
    return len(values)
total = 0
for n in range(4):
    total += emit(list(range(n)))
    print('after', n)
sys.stdout.write('%d total\\n' % total)
sys.stdout.write('')
sys.stdout.write(f'{total}|\\u00e9\\n')
'''

ALIASED = 'import sys as system\nsystem.stdout.write(str(12) + "\\n")\nprint(3)\n'

LINKED = (
    # Non-text arguments raise TypeError on the general path.
    "import sys\ntry:\n    sys.stdout.write(5)\nexcept TypeError as error:\n    print(error)\n",
    # The write result is used.
    "import sys\ncount = sys.stdout.write('abc\\n')\nprint(count)\n",
    "import sys\nwrite = sys.stdout.write\nwrite('x\\n')\nsys.stdout.flush()\n",
    "from sys import stdout\nstdout.write('y\\n')\n",
)


class ScalarStdoutSelection(unittest.TestCase):
    def test_text_writes_use_the_scalar_path(self):
        for source in (PLAIN, ALIASED):
            for integer in ('i64', 'i128'):
                with self.subTest(source=source, integer=integer):
                    result = transpile(source, TranspileOptions(integer=integer, license='none', arithmetic='python'))
                    self.assertTrue(result.success, result.diagnostics)
                    self.assertNotIn('ClassScope', result.rust_source)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ScalarStdoutExecution(unittest.TestCase):
    compare = execution.NativeMappingMutationTests.compare

    def test_programs_match_cpython(self):
        for source in (PLAIN, ALIASED, *LINKED):
            with self.subTest(source=source):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
