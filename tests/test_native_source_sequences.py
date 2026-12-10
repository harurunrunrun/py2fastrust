"""Forward source sequence iteration and unpacking over ordinary __getitem__."""
import unittest

from test_native_exception_handlers import compare


class NativeSourceSequenceTests(unittest.TestCase):
    def test_materializers_unpacking_and_iteration_precedence(self):
        compare(self, '''class Route:
    def __getitem__(self, index):
        print("get", index)
        return [3, 7][index]

class Child(Route):
    pass

class Overridden(Route):
    def __iter__(self):
        return iter([8, 9])

print(list(Route()))
first, last = Child()
print(first, last)
print(tuple(Route()))
print(list(Overridden()))
for value in Route():
    print(value)
print(7 in Route(), 4 in Route())
print(list(zip(Route(), Route())))
print([item + 1 for item in Route()])

def collect(flag):
    print(list(Route() if flag else [11]))

collect(True)
collect(False)
''', '')

    def test_retry_and_sticky_exhaustion(self):
        compare(self, '''class End(IndexError):
    pass

class Route:
    def __init__(self, stop):
        self.stop = stop
        self.calls = 0
    def __getitem__(self, index):
        print("get", index)
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("retry")
        if index == 2:
            if self.stop:
                raise StopIteration("stop")
            raise End("end")
        return index + 3

for stop in [False, True]:
    items = iter(Route(stop))
    alias = items
    try:
        next(items)
    except RuntimeError as error:
        print(str(error))
    print(next(alias), list(items), next(alias, 9))
''', '')

    def test_length_hints_follow_the_actual_consumer_order(self):
        compare(self, '''class Route:
    def __len__(self):
        print("len")
        return 3
    def __getitem__(self, index):
        print("get", index)
        return [2, 5, 7][index]

print(list(Route()))
cursor = iter(Route())
print(next(cursor))
print(list(cursor))
print(list(cursor))
print(tuple(Route()))
print(tuple(iter(Route())))
first, *rest, last = Route()
print(first, rest, last)
''', '')
