"""Bound method metadata comes from the same captured callable and receiver."""
import unittest

from test_native_exception_handlers import compare


class NativeBoundMethodMetadataTests(unittest.TestCase):
    def test_receiver_identity_and_finite_method_targets(self):
        compare(self, '''class Policy:
    def __init__(self, value):
        self.value = value

    def score(self, bonus=1):
        return self.value + bonus

class Other:
    def grade(self):
        return 9

policy = Policy(3)
other = Other()
saved = policy.score
policy = Policy(6)
print(saved.__name__, saved.__self__ is policy, saved.__self__.value)
saved.__self__.value += 1
print(saved.__func__ is Policy.score, saved.__func__(saved.__self__, 2), saved())
route = saved if input() == "score" else other.grade
print(route.__name__, route.__self__ is other, route.__func__ is Policy.score, route())
''', 'grade\n')

    def test_inherited_class_method_retains_actual_class(self):
        compare(self, '''class Factory:
    @classmethod
    def payload(cls):
        return cls

class Derived(Factory):
    pass

method = Derived.payload
print(method.__name__, method.__self__ is Derived)
print(method.__func__ is Factory.payload.__func__, method.__func__(Derived) is Derived)
''', '', integers=('i64',))

    def test_slot_replacement_and_wrapped_name_keep_original_function(self):
        compare(self, '''from functools import wraps

def original(self):
    return 3

@wraps(original)
def implementation(self):
    return 9

class Policy:
    score = implementation

def replacement(self):
    return 7

policy = Policy()
saved = policy.score
Policy.score = replacement
print(saved.__name__, saved.__func__ is implementation, saved())
print(policy.score.__name__, policy.score.__func__ is replacement, policy.score())
''', '', integers=('i64',))


if __name__ == '__main__':
    unittest.main()
