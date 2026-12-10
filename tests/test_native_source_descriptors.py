"""Non-data source descriptors observe class identity and instance precedence."""
import unittest

from test_native_exception_handlers import compare


class SourceDescriptorTests(unittest.TestCase):
    def test_original_source_descriptor(self):
        compare(self, '''class Gain:
    def __get__(self, obj, owner):
        return 7
class Move:
    gain = Gain()
print(Move().gain)
''', '')

    def test_class_access_and_shared_descriptor_state(self):
        compare(self, '''class Gain:
    def __init__(self):
        self.count = 0
    def __get__(self, obj, owner):
        self.count += 1
        print(owner.__name__, obj is None)
        return self.count
class Move:
    gain = Gain()
class Child(Move):
    pass
print(Move.gain, Child().gain)
''', '')

    def test_non_data_descriptor_yields_to_instance_field(self):
        compare(self, '''class Gain:
    def __get__(self, obj, owner):
        print("get")
        return 7
class Move:
    gain = Gain()
    def __init__(self):
        self.gain = 12
m = Move()
print(m.gain)
del m.gain
print(m.gain)
''', '')

    def test_descriptor_and_raw_field_on_alternative_classes(self):
        compare(self, '''class Gain:
    def __get__(self, obj, owner):
        print("get")
        return 7
class First:
    gain = Gain()
class Second:
    gain = 9
def read(value):
    print(value.gain)
read(First())
read(Second())
''', '')
