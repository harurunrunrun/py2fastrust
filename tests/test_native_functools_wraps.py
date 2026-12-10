"""functools.wraps keeps the wrapper callable and exposes CPython metadata."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


METADATA = '''from functools import wraps as preserve

def score(x):
    """original scorer"""
    return x + 2

deco = preserve(wrapped=score)

@deco
def wrapped(x):
    """wrapper documentation"""
    return score(x) * 2

@preserve(wrapped)
def twice(x):
    return wrapped(x) + 1

print(wrapped(3), twice(3))
print(wrapped.__name__, wrapped.__qualname__, wrapped.__module__, wrapped.__doc__)
print(twice.__name__, twice.__qualname__, twice.__module__, twice.__doc__)
print(wrapped is score, wrapped.__wrapped__ is score, twice.__wrapped__ is wrapped)
print(wrapped.__wrapped__(7), twice.__wrapped__.__wrapped__(4))

def bare():
    return 1

@preserve(bare)
def nodoc():
    """this is replaced by None"""
    return bare()

print(nodoc.__doc__, nodoc.__wrapped__ is bare)
'''


class NativeFunctoolsWrapsTests(unittest.TestCase):
    def test_identity_metadata_and_application(self):
        compare(self, METADATA, '', integers=('i64', 'bigint'))

    def test_custom_metadata_copy_is_positioned(self):
        result = transpile('from functools import wraps\ndef source(): pass\n@wraps(source, assigned=())\ndef wrapper(): pass\n')
        self.assertFalse(result.success)
        self.assertIn('default assigned and updated metadata fields', result.diagnostics[0].message)

    def test_wrapped_lazy_annotations_are_positioned(self):
        result = transpile('from functools import wraps\ndef source() -> int: pass\n@wraps(source)\ndef wrapper() -> str: pass\nprint(wrapper.__annotations__)\n')
        self.assertFalse(result.success)
        self.assertIn('annotations copied by functools.wraps', result.diagnostics[0].message)
