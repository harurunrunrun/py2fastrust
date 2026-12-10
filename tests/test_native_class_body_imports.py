"""Original class-body imports populate class slots at the actual import event."""

from pathlib import Path
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
import test_native_module_linking as linked_tests


class ClassBodyImportTests(unittest.TestCase):
    exercise = linked_tests.NativeLinkedModuleTests.exercise

    def test_reported_local_module_scalar(self):
        self.exercise({
            'main.py': '''class Ranker:
    from rates import limit
    extra = limit + 1

print(Ranker.extra)
''',
            'rates.py': 'limit = 2\n',
        })

    def test_order_snapshot_aliases_defaults_and_module_scope(self):
        self.exercise({
            'main.py': '''limit = 99
print("before")

class Ranker:
    from rates import limit, __weight as private, values
    extra = limit + private
    values.append(extra)
    def default(self, value=limit):
        return value

print("after")
import rates
rates.limit = 100
print(Ranker.limit, Ranker.extra, Ranker().default(), rates.values)
print(limit, "private" in globals(), "values" in globals())
''',
            'rates.py': 'print("rates")\nlimit = 2\n__weight = 1\n_Ranker__weight = 7\nvalues = [4]\n',
        })

    def test_class_import_shadows_a_base_member(self):
        self.exercise({
            'main.py': '''class Before:
    from rates import low as score

class After(Before):
    from rates import high as score
    import rates as data
    result = data.low + score

print(Before.score, After.score, After.result, After.data.high)
''',
            'rates.py': 'low = 3\nhigh = 8\n',
        })

    def test_missing_import_in_class_keeps_original_frames(self):
        self.exercise({
            'main.py': '''class Ranker:
    print("building")
    from rates import missing
    print("unreachable")
''',
            'rates.py': 'limit = 2\n',
        })

    def test_import_that_conflicts_with_a_slot_is_positioned(self):
        source = '''class Ranker:
    __slots__ = ("limit",)
    from rates import limit

print(Ranker())
'''
        with tempfile.TemporaryDirectory(prefix='pytors-class-import-') as directory:
            root = Path(directory)
            (root / 'rates.py').write_text('limit = 2\n')
            result = transpile(source, TranspileOptions(filename=str(root / 'main.py'), license='none'))
        self.assertFalse(result.success)
        self.assertIn('conflicts with class variable', result.diagnostics[0].message)

    def test_imported_namedtuple_field_default_is_positioned(self):
        source = '''from typing import NamedTuple

class Ranker(NamedTuple):
    limit: int
    from rates import limit

print(Ranker())
'''
        with tempfile.TemporaryDirectory(prefix='pytors-class-import-') as directory:
            root = Path(directory)
            (root / 'rates.py').write_text('limit = 2\n')
            result = transpile(source, TranspileOptions(filename=str(root / 'main.py'), license='none'))
        self.assertFalse(result.success)
        self.assertIn('factory default binding', result.diagnostics[0].message)
