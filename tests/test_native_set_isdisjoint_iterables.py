"""set.isdisjoint with dictionaries and other iterables (#598)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''occupied = {(1, 2)}
corners = {(3, 4): 0, (1, 2): 1}
print(occupied.isdisjoint(corners))
print({1, 2}.isdisjoint([3, 4]), frozenset({5}).isdisjoint(range(5)), {"a"}.isdisjoint("bca"))
def probe(values):
    for v in values:
        print("probe", v)
        yield v
print({1}.isdisjoint(probe([0, 1, 2, 3])))
print(set().isdisjoint(probe([7])))
'''

UNHASHABLE = '''print({1}.isdisjoint([[1]]))
'''


class SetIsdisjointIterableTests(unittest.TestCase):
    def test_iterables_and_short_circuit(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))

    def test_unhashable_item(self):
        compare(self, UNHASHABLE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
