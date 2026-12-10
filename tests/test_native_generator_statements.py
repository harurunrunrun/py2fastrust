"""match statements and local imports inside source generators."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


MATCHES = 'def moves():\n    match 1:\n        case 1:\n            yield 7\n\nprint(next(moves()))\n\ndef gen(items):\n    for item in items:\n        match item:\n            case [0]:\n                yield -1\n            case [a, b] if a < b:\n                yield a + b\n            case [a, *rest]:\n                yield len(rest)\n            case _:\n                yield 99\n        yield 0\n    yield 100\n\nprint(list(gen([[0], [1, 2], [5, 1, 1], [3, 1], []])))\n\ndef labels(n):\n    match n % 3:\n        case 0 | 1 as small:\n            yield small\n            yield small + 1\n        case other:\n            yield other * 10\n\nprint([x for k in range(4) for x in labels(k)])\n'

IMPORTER = """def choose():
    from scores import value
    yield value
    yield value + 1


print(list(choose()))
"""


class GeneratorStatements(unittest.TestCase):
    def run_program(self, source, files=None):
        directory = Path(tempfile.mkdtemp())
        try:
            for name, text in (files or {}).items():(directory / name).write_text(text)
            (directory / 'main.py').write_text(source)
            result = transpile(source, TranspileOptions(license='none', arithmetic='python', filename=str(directory / 'main.py')))
            self.assertTrue(result.success, result.diagnostics)
            expected = subprocess.run([sys.executable, 'main.py'], cwd=directory, capture_output=True, text=True, timeout=60)
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)

    def test_match_statements(self):
        self.run_program(MATCHES)

    def test_return_payload_keeps_generator_factory_type_and_repr(self):
        from native_boundaries import converted_or_positioned
        source = ('def factory():\n'
                  '    def items(value):\n'
                  '        return value\n'
                  '        yield from [2]\n'
                  '    return items(7)\n'
                  'cursor = factory()\n'
                  'print(cursor, repr(cursor))\n'
                  'print(list(cursor))\n')
        self.assertTrue(converted_or_positioned(self, source))

    def test_source_module_import(self):
        self.run_program(IMPORTER, {'scores.py': 'value = 4\n'})


if __name__ == '__main__':
    unittest.main()
