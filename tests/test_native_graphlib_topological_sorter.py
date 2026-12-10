"""graphlib.TopologicalSorter retains CPython's graph and cursor order."""

import shutil
import unittest

from tests import test_native_union_ordering as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class NativeGraphlibTests(unittest.TestCase):
    setUpClass = classmethod(execution.NativeUnionOrderingTests.setUpClass.__func__)
    tearDownClass = classmethod(execution.NativeUnionOrderingTests.tearDownClass.__func__)
    compile = execution.NativeUnionOrderingTests.compile
    exercise = execution.NativeUnionOrderingTests.exercise

    def test_dictionary_and_empty_graph(self):
        self.exercise("""from graphlib import TopologicalSorter
import graphlib
print(tuple(TopologicalSorter({1: (0,)}).static_order()))
graph = {'task': ['right', 'left'], 'left': [], 'cleanup': ['task']}
print(tuple(graphlib.TopologicalSorter(graph=graph).static_order()))
print(tuple(TopologicalSorter().static_order()), tuple(TopologicalSorter({}).static_order()))
""", ("",), modes=("i64", "bigint"))

    def test_original_vertex_values_duplicate_edges_and_shared_cursor_state(self):
        self.exercise("""from graphlib import TopologicalSorter
sorter = TopologicalSorter({True: (0, 0), 3: (1,), 4: ()})
first = sorter.static_order()
second = sorter.static_order()
print(next(first))
try:
    print(next(second))
except ValueError as error:
    print(str(error))
print(tuple(first), next(second, -1))
""", ("",), modes=("i64", "bigint"))

    def test_cycle_error_is_lazy_and_closes_the_iterator(self):
        self.exercise("""from graphlib import TopologicalSorter
sorter = TopologicalSorter({'b': ('c',), 'c': ('b',), 'independent': ()})
it = sorter.static_order()
print('created')
try:
    print(next(it))
except ValueError as error:
    print(str(error))
print(next(it, 'closed'))
""", ("",), modes=("i64", "bigint"))


if __name__ == '__main__':
    unittest.main()
