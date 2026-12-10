"""Attribute builtins use the original typed instance slot and argument order."""
import unittest

from test_native_exception_handlers import compare


class InstanceAttributeTests(unittest.TestCase):
    def test_presence_none_deletion_and_type_change(self):
        compare(self, '''class Move:
    def __init__(self):
        self.gain = None

move = Move()
copy = move
print(hasattr(move, "gain"), getattr(move, "gain"))
del move.gain
print(hasattr(copy, "gain"), getattr(copy, "gain", "missing"))
setattr(copy, "gain", 7)
print(hasattr(move, "gain"), getattr(move, "gain"), move.gain)
''', '')

    def test_receiver_and_default_capture_precede_read(self):
        compare(self, '''class Move:
    def __init__(self):
        self.gain = 7

move = Move()
def receiver():
    print("receiver")
    return move
def default():
    print("default")
    setattr(move, "gain", 9)
    return -1
print(getattr(receiver(), "gain", default()))
''', '')

    def test_unassigned_field_and_new_location(self):
        compare(self, '''class Move:
    pass
move = Move()
print(hasattr(move, "unknown"))
try:
    getattr(move, "unknown")
except AttributeError as error:
    print(error)
setattr(move, "score", 8)
print(move.score, getattr(move, "score"))
''', '')
