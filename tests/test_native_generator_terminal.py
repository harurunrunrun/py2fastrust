"""Source generator return values use the existing typed StopIteration path."""
import unittest

from test_native_exception_handlers import compare


class NativeGeneratorTerminalTests(unittest.TestCase):
    def test_original_terminal_score(self):
        compare(self, '''def moves():
    yield 7
    return 8
it=moves()
print(next(it))
try:next(it)
except StopIteration as e:print(str(e))
''', '')

    def test_value_args_and_repeated_exhaustion(self):
        compare(self, '''def route(flag):
    yield 1
    return (7, "done") if flag else None
for flag in (True, False):
    it=route(flag)
    print(next(it))
    for _ in range(2):
        try:
            next(it)
        except StopIteration as e:
            print(e.value, e.args)
''', '')

    def test_iteration_clears_the_payload_and_return_effects_stay(self):
        compare(self, '''def inspect(value):
    print("returned", value)
    return value
def cursor(value):
    yield 2
    return inspect(value)
it=cursor(5)
print(next(it))
print(next(it, -1), next(it, -2))
print(list(cursor(7)))
it=cursor(None)
print(list(it))
try:
    next(it)
except StopIteration as error:
    print(error.value, error.args)
''', '')

    def test_return_call_with_only_none_result_is_evaluated(self):
        compare(self, '''def done():
    print("effect")
def cursor():
    yield 4
    return done()
print(list(cursor()))
''', '')

    def test_returned_stop_iteration_origin_is_the_consumer(self):
        compare(self, '''def cursor():
    yield 4
    return "end"
it=cursor()
print(next(it))
next(it)
''', '')

    def test_propagating_another_generators_stop_is_pep479(self):
        compare(self, '''def inner():
    yield 1
    return 5
def outer():
    nested=inner()
    print(next(nested))
    yield 2
    return next(nested)
it=outer()
print(next(it))
next(it)
''', '')

    def test_send_receives_terminal_value_through_shared_cursor(self):
        compare(self, '''def cursor():
    yield 7
    return 8
it=cursor()
alias=it
print(it.send(None))
try:
    alias.send(None)
except StopIteration as terminal:
    print(terminal.value, terminal.args)
try:
    next(it)
except StopIteration as exhausted:
    print(exhausted.value, exhausted.args)
''', '')

    def test_list_delegation_can_finish_with_a_terminal_value(self):
        compare(self, '''def cursor(items):
    yield from items
    return "done"
it=cursor([4, 5])
print(next(it), next(it))
try:
    next(it)
except StopIteration as terminal:
    print(terminal.value, terminal.args)
''', '')
