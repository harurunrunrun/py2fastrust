"""Materialized product pools and positions survive a source generator yield."""
import unittest

from test_native_exception_handlers import compare


class SuspendedProductTests(unittest.TestCase):
    def test_retained_cursor_and_alias_share_progress(self):
        compare(self, '''from itertools import product

def cells():
    cursor = product((0, 1))
    alias = cursor
    yield next(cursor)
    for cell in alias:
        yield cell

print(list(cells()))
''', '')

    def test_pools_are_materialized_and_elements_keep_identity(self):
        compare(self, '''from itertools import product

def cells(source):
    cursor = product(source, ("L", "R"))
    source[0] = [99]
    for item, column in cursor:
        yield item, column

row = [4]
items = [row, [8]]
generated = cells(items)
entry, direction = next(generated)
entry.append(5)
print(direction, entry is row, items[0])
print(list(generated))
''', '')
