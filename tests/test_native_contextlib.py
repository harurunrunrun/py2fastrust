"""Typed nullcontext and suppress reuse source context-manager flow."""
import unittest

from test_native_exception_handlers import compare


class NativeContextlibTests(unittest.TestCase):
    def test_simple_nullcontext(self):
        compare(self, '''from contextlib import nullcontext
with nullcontext(7) as score:
    print(score)
''', '')

    def test_simple_suppress(self):
        compare(self, '''from contextlib import suppress
with suppress(IndexError):
    raise IndexError('no move')
print('continue')
''', '')

    def test_aliases_entry_payload_and_source_cleanup(self):
        compare(self, '''import contextlib as context
class Guard:
    def __enter__(self):
        print('enter')
    def __exit__(self, typ, value, trace):
        print('cleanup')
data = [7]
manager = context.nullcontext(enter_result=data)
def run(ctx):
    with Guard(), ctx as score:
        score.append(8)
        return score
print(run(manager), data)
with context.nullcontext() as empty:
    print(empty)
''', '')

    def test_suppression_exception_hierarchy_and_unsuppressed_errors(self):
        compare(self, '''from contextlib import suppress as skip
class Broken(ValueError):
    pass
with skip(LookupError):
    {}['absent']
with skip((ValueError, IndexError)) as entered:
    print(entered)
    raise Broken('bad')
try:
    with skip(IndexError):
        raise TypeError('leave')
except TypeError as error:
    print(error)
try:
    with skip():
        raise ValueError('empty')
except ValueError as error:
    print(error)
''', '')

    def test_exit_and_loop_flow(self):
        compare(self, '''from contextlib import suppress, nullcontext
with suppress(BaseException):
    exit(8)
for score in range(4):
    with suppress(IndexError), nullcontext(score) as value:
        if value == 0:
            continue
        if value == 3:
            break
        if value == 1:
            raise IndexError('skip')
        print(value)
print('done')
''', '')

    def test_argument_evaluation_and_call_binding(self):
        compare(self, """from contextlib import nullcontext, suppress
def identify():
    print('evaluate')
    return IndexError
with suppress(identify()):
    raise IndexError('inside')
try:
    nullcontext(1, enter_result=2, other=3)
except TypeError as error:
    print(error)
""", '')
