"""Typed specialized exception constructors follow CPython payload semantics."""

import unittest

from test_native_exception_handlers import compare


PINNED = r'''try:
    raise KeyError('gate')
except KeyError as error:
    print(str(error))

try:
    raise OSError(2, 'missing', 'route.txt')
except FileNotFoundError as error:
    print(str(error))

try:
    raise UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid start byte')
except UnicodeDecodeError as error:
    print(str(error))
'''


KEY = '''print(str(KeyError()), str(KeyError("a", 2)), str(KeyError("quote's text")))
key = [1]
try:
    raise KeyError(key)
except LookupError as error:
    key.append(2)
    print(str(error), error.args)
'''


OS_ERRORS = '''for code in [2, 13, 11, 104, 999]:
    error = OSError(code, 'missing', 'old', None, 'new')
    print(isinstance(error, FileNotFoundError), isinstance(error, ConnectionError))
    print(str(error), repr(error), error.args, error.errno, error.strerror, error.filename, error.filename2)
print(OSError(), OSError(2), OSError(2.0, 'float'), OSError(True, 'bool'))
print(OSError(2, 'missing', None, None, 'ignored').args)
for code in (11, 2):
    special = OSError(code, 'message', 3)
    print(str(special), repr(special), special.args, special.filename)
try:
    raise OSError(2, 'file missing', 'x')
except FileNotFoundError as caught:
    print(caught.filename, caught.errno, caught.args)
print(BlockingIOError(11, 'would block', 9).characters_written)
'''


DECODE = '''single = UnicodeDecodeError('utf-8', b'ax', True, 2, 'bad')
span = UnicodeDecodeError('utf-8', b'ax', -2, 4, 'range')
print(single, span, repr(single))
print(single.encoding, single.object, single.start, single.end, single.reason, single.args)
try:
    raise single
except UnicodeError as caught:
    print(caught.encoding, caught.object, caught.start, caught.end, caught.reason, caught.args)
'''


INVALID = '''try:
    UnicodeDecodeError()
except TypeError as error:
    print(str(error))
try:
    UnicodeDecodeError(None, 3, 0, 1, 5)
except TypeError as error:
    print(str(error))
try:
    UnicodeDecodeError('utf-8', 3, 0, 1, 5)
except TypeError as error:
    print(str(error))
try:
    UnicodeDecodeError('utf-8', 3, 0, 1, 'reason')
except TypeError as error:
    print(str(error))
try:
    UnicodeDecodeError('utf-8', b'x', 0.5, 1, 'reason')
except TypeError as error:
    print(str(error))
try:
    OSError(11, 'would block', 3.5)
except TypeError as error:
    print(str(error))
'''


class NativeSpecialExceptionsTests(unittest.TestCase):
    def test_pinned_cases(self):
        compare(self, PINNED, '', integers=('i64', 'bigint'))

    def test_keyerror_single_repr_and_live_argument(self):
        compare(self, KEY, '', integers=('i64', 'bigint'))

    def test_dynamic_errno_and_filename_or_written_payload(self):
        compare(self, OS_ERRORS, '', integers=('i64', 'bigint'))

    def test_unicode_decode_ranges_and_typed_fields(self):
        compare(self, DECODE, '', integers=('i64', 'bigint'))

    def test_constructor_validation_order(self):
        compare(self, INVALID, '', integers=('i64', 'bigint'))
