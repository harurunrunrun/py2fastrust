"""Dictionary update preserves earlier writes and separate row error notes."""

import unittest

from test_native_exception_handlers import compare


class DictUpdatePairNoteTests(unittest.TestCase):
    def test_caught_failure_preserves_writes_and_skips_keyword_inserts(self):
        compare(self, '''target = {'base': 7}
def rows():
    print("first row", target)
    yield 'first', 8
    print("invalid row", target)
    yield None
    print("not reached")
    yield 'last', 9
def keyword():
    print("keyword evaluated")
    return 42
put = target.update
try:
    put(rows(), after=keyword())
except TypeError as error:
    print(str(error))
print(target)
try:
    target.update([42])
except TypeError as error:
    print(str(error))
try:
    dict([(1, 2), None])
except TypeError as error:
    print(str(error))
''', '')

    def test_reraised_error_displays_note_separately(self):
        compare(self, '''target = {1: 5}
try:
    target.update([(2, 7), (3, 9), None])
except TypeError as error:
    print(str(error))
    print(target)
    raise
''', '')

    def test_noniterable_outer_does_not_add_row_note(self):
        compare(self, '''target = {1: 5}
try:
    target.update(None)
except TypeError as error:
    print(str(error))
    raise
''', '')
