"""Source __set_name__ receives the new owner and raw class namespace values."""
import unittest

from test_native_exception_handlers import compare


EXACT = '''class Capacity:
    def __set_name__(self, owner, name):
        self.name = name

class Shelf:
    width = Capacity()

print(Shelf.width.name, int(input()))
'''


ORDER = '''class Hook:
    def __init__(self, label):
        self.label = label

    def __set_name__(self, owner, name):
        print(self.label, owner.__name__, name, "Shelf" in globals())
        self.owner = owner
        self.name = name

shared = Hook("shared")

class Shelf:
    left = shared
    removed = Hook("unused")
    if int(input()):
        middle = Hook("middle")
    del removed
    right = shared
    left = Hook("replacement")
    removed = Hook("reinserted")

class Child(Shelf):
    pass

print(Shelf.left.owner is Shelf, Shelf.right is shared, Shelf.right.name)
print(Child.right is shared, "Shelf" in globals())
'''


SNAPSHOT = '''class Hook:
    def __init__(self, label):
        self.label = label

    def __set_name__(self, owner, name):
        print("hook", self.label, name)

replacement = Hook("replacement")

class Replace:
    def __set_name__(self, owner, name):
        owner.tail = replacement
        print("replace", name)

class Shelf:
    lead = Replace()
    tail = Hook("snapshot")

print(Shelf.tail.label)
'''


FAILURE = '''class Hook:
    def __set_name__(self, owner, name):
        print("hook", name)
        if name == "broken":
            raise ValueError("bad descriptor")

class Shelf:
    first = Hook()
    broken = Hook()
    last = Hook()
'''


class NativeSourceSetNameTests(unittest.TestCase):
    def test_original_shelf_program(self):
        compare(self, EXACT, '6\n', integers=('i64', 'bigint'))

    def test_rebinding_insertion_order_and_owner_identity(self):
        compare(self, ORDER, '1\n', integers=('i64', 'bigint'))

    def test_namespace_snapshot_before_any_callback(self):
        compare(self, SNAPSHOT, '', integers=('i64', 'bigint'))

    def test_exception_note_and_short_circuit(self):
        compare(self, FAILURE, '', integers=('i64', 'bigint'))
