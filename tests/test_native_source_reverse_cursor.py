"""Typed reversed() follows the source sequence slots and exhaustion rules."""
import unittest

from test_native_exception_handlers import compare


class NativeSourceReverseCursorTests(unittest.TestCase):
    def test_exact_source_sequence(self):
        compare(self, '''class Route:
    def __len__(self):
        return 2
    def __getitem__(self, index):
        return [3, 7][index]
print(list(reversed(Route())))
''', '')

    def test_live_sequence_callbacks_and_cursor_alias(self):
        compare(self, '''class Route:
    def __init__(self, rows):
        self.rows = rows
    def __len__(self):
        print('length')
        return len(self.rows)
    def __getitem__(self, index):
        print('item', index)
        return self.rows[index]
rows = [3, 4, 7]
cursor = reversed(Route(rows))
alias = cursor
print('constructed', isinstance(cursor, reversed))
print(next(alias))
rows[1] = 9
print(list(cursor))
print(list(alias))
''', '')

    def test_error_exhaustion_and_length_hint(self):
        compare(self, '''class Finished(IndexError):
    pass
class Route:
    def __init__(self, mode):
        self.mode = mode
        self.measures = 0
    def __len__(self):
        self.measures += 1
        if self.measures > 1:
            raise TypeError('skip length hint')
        return 2
    def __getitem__(self, index):
        print('item', self.mode, index)
        if self.mode == 1:
            raise Finished('done')
        if self.mode == 2:
            raise StopIteration('done')
        if self.mode == 3:
            raise ValueError('failed')
        return index
print(list(reversed(Route(0))))
for mode in (1, 2):
    cursor = reversed(Route(mode))
    print(next(cursor, -1), next(cursor, -2))
cursor = reversed(Route(3))
try:
    next(cursor)
except ValueError as error:
    print(error)
print(next(cursor, -3))
''', '')

    def test_inherited_size_and_materializer_hints(self):
        compare(self, '''class Routes:
    def __len__(self):
        print('size')
        return 2
    def __getitem__(self, index):
        return [7, 3][index]
class Inherited(Routes):
    pass
cursor = reversed(Inherited())
print(tuple(cursor))
print(sorted(reversed(Inherited())))
values = [10]
values.extend(reversed(Inherited()))
print(values)
''', '')

    def test_explicit_reverse_hook_precedes_sequence(self):
        compare(self, '''class Route:
    def __len__(self):
        raise ValueError('unused size')
    def __getitem__(self, index):
        raise ValueError('unused item')
    def __reversed__(self):
        return [9, 2]
print(reversed(Route()))
''', '')

    def test_cleared_index_error_retains_its_original_traceback(self):
        compare(self, """problem = IndexError('saved')
class Route:
    def __len__(self):
        return 2
    def __getitem__(self, index):
        raise problem
print(list(reversed(Route())))
raise problem
""", '')
