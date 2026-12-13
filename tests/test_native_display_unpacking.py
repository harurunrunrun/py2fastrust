"""Starred set/tuple displays, empty-list element defaults, set differences and dataclass factories."""
import unittest

from test_native_exception_handlers import compare

SOURCE = '''from dataclasses import dataclass, field
a = [1, 2]
print(len({0, *a}), sorted({*a, 5, *range(3)}), {*()} == set(), sorted({*map(abs, [-1, 1, 2])}))
op = (1, 2)
print((0, *op), (*op, "x", *op), (*[3, 4],), (*range(2), 9), len((*op,)))
x, y, z = (*op, 5)
print(x + y + z)
c = []
for i in range(2):
    if i:
        c = [complex(i, 1)]
for v in c:
    print(v.real)
e = []
for i in range(2):
    if i:
        e = [2.5]
for v in e:
    print(v.is_integer())
print(hash(tuple([])), sum([]), sorted([]))
for s in [{1, 2}, {3, 1}]:
    diff = s.difference(range(2))
    diff.add(9)
    print(len(s.difference([1])), sorted(diff), sorted(s))
@dataclass
class Job:
    deps: set = field(default_factory=set)
    info: dict = field(default_factory=dict)
j = Job()
j.deps.add(3)
j.info["a"] = 1
k = Job()
print(len(Job().deps), j.deps, k.deps, j.info, k.info, Job({1, 2}).deps)
'''


class NativeDisplayUnpackingTests(unittest.TestCase):
    def test_displays(self):
        compare(self, SOURCE, '', integers=('i64', 'bigint'))


if __name__ == '__main__':
    unittest.main()
