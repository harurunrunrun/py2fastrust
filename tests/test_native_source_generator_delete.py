"""Item and slice deletion inside source generators (#594)."""
import unittest

from test_native_exception_handlers import compare


REPORTED = '''seen = {1: 2}
def visit(i):
    del seen[i]
    yield i
print(list(visit(1)), seen)
'''

BETWEEN = '''edges = {1: "a", 2: "b", 3: "c"}
values = [0, 1, 2, 3, 4, 5]
def walk(keys):
    for k in keys:
        yield k, len(edges)
        del edges[k]
        del values[1:3]
    yield sorted(edges), values
it = walk([1, 3])
print(next(it))
print(edges, values)
print(list(it))
'''

MISSING = '''seen = {1: 2}
def visit(i):
    yield i
    del seen[i]
    yield -i
print(list(visit(1)))
print(list(visit(1)))
'''


class SourceGeneratorDeleteTests(unittest.TestCase):
    def test_reported_dictionary_entry(self):
        compare(self, REPORTED, '', integers=('i64', 'bigint'))

    def test_deletes_between_suspensions(self):
        compare(self, BETWEEN, '', integers=('i64', 'bigint'))

    def test_missing_key_raises_inside_generator(self):
        compare(self, MISSING, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
