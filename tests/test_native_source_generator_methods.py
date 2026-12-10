"""Direct generator methods operate on the original suspended source frame."""
import unittest

from test_native_exception_handlers import compare


class SourceGeneratorMethodTests(unittest.TestCase):
    def test_send_none_and_close_preserve_alias_and_start_order(self):
        compare(self, '''def moves():
    print("start")
    yield 7
    print("resume")
    yield 9
def send_value():
    print("send argument")
    return None

closed = moves()
print(closed.close(), next(closed, -1))
active = moves()
alias = active
print(active.send(send_value()))
print(next(alias), alias.close(), next(active, -1))
''', '')

    def test_throw_closes_the_shared_frame(self):
        compare(self, '''def moves():
    yield 7
    print("after yield")

stream = moves()
alias = stream
print(next(alias))
try:
    stream.throw(ValueError("done"))
except ValueError as error:
    print(error)
print(next(alias, -1))
''', '')

    def test_thrown_exception_has_the_original_yield_frame(self):
        compare(self, '''def moves():
    yield 7

stream = moves()
print(next(stream))
stream.throw(ValueError("done"))
''', '')
