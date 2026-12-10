"""Source generators can suspend with an owned generator-expression cursor."""
import unittest
from unittest.mock import patch

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


CAPTURED = """def rows(offset):
    items = (i + offset for i in [1, 2])
    yield next(items)
    offset = 10
    yield next(items)
print(list(rows(3)))
"""


class SourceRetainedGeneratorExecutionTests(unittest.TestCase):
    def test_yield_and_store_original_generator_expressions(self):
        compare(self, """def yielded():
    yield (i for i in [1])
print(list(next(yielded())))

def stored():
    items = (i for i in [1, 2])
    yield next(items)
    yield next(items)
print(list(stored()))
""", "")

    def test_suspended_cursor_reads_the_live_lexical_cell(self):
        compare(self, CAPTURED, "")

    def test_yielded_cursors_share_live_cells_after_exhausting_the_parent(self):
        compare(self, """def rows():
    for start in [0, 10]:
        yield (i + start for i in [1, 2])
outer = rows()
first = next(outer)
second = next(outer)
print(next(outer, None) is None)
print(next(first), next(second), list(first), list(second))
""", "")

    def test_nested_comprehension_cursors_remain_at_their_current_clauses(self):
        compare(self, """def rows():
    items = (i + j for i in [1, 2] for j in [10, 20])
    yield next(items)
    yield next(items)
    yield next(items)
    yield next(items)
print(list(rows()))
""", "")


class SourceRetainedGeneratorOwnershipTests(unittest.TestCase):
    def test_missing_retained_lexical_edge_does_not_authorize_suspension(self):
        from py2fastrust import native_source_generator_cursor_ownership as ownership

        original = ownership.capture
        removed = set()

        def capture_without_environment(model, edges):
            changed = {key: set(values) for key, values in edges.items()}
            for record in model.iterators.records:
                if record.operation != 'retained_generator_expression':
                    continue
                retained = changed['iterator', record.index]
                environments = {target for target in retained if target[0] == 'environment'}
                removed.update(environments)
                retained.difference_update(environments)
            original(model, changed)

        with patch.object(ownership, 'capture', capture_without_environment):
            result = transpile(CAPTURED, TranspileOptions(filename='missing_edge.py'))
        self.assertTrue(removed)
        self.assertFalse(result.success)
        self.assertTrue(any(d.code == 'E006' and d.line == 1 and 'coverage' in d.message
                            for d in result.diagnostics), result.diagnostics)

    def test_real_environment_cycle_stays_positioned(self):
        result = transpile("""def rows():
    items = (i for i in [1] if items)
    yield next(items)
print(list(rows()))
""", TranspileOptions(filename='cursor_cycle.py'))
        self.assertFalse(result.success)
        self.assertTrue(any(d.code == 'E006' and d.line == 1 and 'cycle' in d.message
                            for d in result.diagnostics), result.diagnostics)
