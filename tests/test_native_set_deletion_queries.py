"""Set deletion distinguishes hash errors, lookup misses and successful deletion."""
import unittest

from test_native_exception_handlers import compare


class NativeSetDeletionQueryTests(unittest.TestCase):
    def test_both_methods_reject_a_list_and_leave_contents_intact(self):
        compare(self, """s = {2}
try:
    s.remove([])
except TypeError as error:
    print(str(error))
print(sorted(s))
try:
    s.discard([])
except TypeError as error:
    print(str(error))
print(sorted(s))
""", "")

    def test_key_protocol_respects_evaluation_order_and_finite_alternatives(self):
        compare(self, """s = {2, 3}

def receiver():
    print('receiver')
    return s

def query(value):
    print('query', value)
    return 2 if value else [2]

for flag in (0, 1):
    try:
        receiver().remove(query(flag))
    except TypeError as error:
        print(str(error))
    print(sorted(s))

try:
    s.discard((3, []))
except TypeError as error:
    print(str(error))
print(sorted(s))
""", "")

    def test_nested_sets_are_unhashable_but_top_level_queries_can_miss(self):
        compare(self, """s = {2}
print(s.discard({1}))
print(s.discard(frozenset({1})))
try:
    s.remove({1})
except KeyError as error:
    print(str(error))
try:
    s.remove((3, {1}))
except TypeError as error:
    print(str(error))
print(sorted(s))
""", "")
