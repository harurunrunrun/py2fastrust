"""Read typed module slots through the original globals view."""
import shutil
import unittest


@unittest.skipUnless(shutil.which("rustc"), "rustc is required")
class GlobalsViewLookupTests(unittest.TestCase):
    def test_live_view_reads(self):
        from test_native_exception_handlers import compare

        source = """\
score = 7
view = globals()
print(view['score'])
score = 'changed'
print(view['score'])
del score
try:
    print(view['score'])
except KeyError as error:
    print(str(error))
score = None
print(globals()['score'])
"""
        compare(self, source, '')

    def test_aliases_and_missing_keys(self):
        from test_native_exception_handlers import compare

        source = """\
items = [1]
view = globals()
def observed():
    values = view['items']
    values.append(2)
    return values
print(observed(), items)
try:
    print(globals()["absent'"])
except KeyError as error:
    print(str(error))
"""
        compare(self, source, '')
