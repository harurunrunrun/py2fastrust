"""Captured Counter.update calls use additive updates on the original owner."""
import unittest

from test_native_exception_handlers import compare


class BoundCounterUpdateTests(unittest.TestCase):
    def test_retains_original_receiver_and_accepts_iterables_mappings_and_keywords(self):
        compare(self, '''from collections import Counter
c = Counter(["a"])
original = c
update = c.update
c = Counter(["new"])
print(update(["a", "b"]))
update({"a": 4, "b": -2}, c=3)
update()
print(original.most_common(), c.most_common())
''', '')

    def test_self_update_and_binding_error(self):
        compare(self, '''from collections import Counter
c = Counter([1, 1, 2])
update = c.update
update(c)
try:
    update([1], [2])
except TypeError as error:
    print(error)
print(c.most_common())
''', '')
