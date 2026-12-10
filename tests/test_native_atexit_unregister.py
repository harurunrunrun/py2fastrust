"""Typed atexit.unregister removes equal callbacks from the live registry."""
import unittest

import test_native_atexit as atexit_tests


class AtexitUnregisterTests(unittest.TestCase):
    compare = atexit_tests.AtexitExecutionTests.compare

    def test_reported_callback_is_cancelled(self):
        self.compare('''import atexit

def show():
    print("registered")

atexit.register(show)
atexit.unregister(show)
print("done")
''')

    def test_alias_cancels_all_registrations_and_preserves_remaining_order(self):
        self.compare('''from atexit import _ncallbacks, register, unregister as cancel

def show(value):
    print(value)

def keep(value):
    print(value)

alias = show
register(keep, "first")
register(show, "removed A")
register(keep, "second")
register(alias, "removed B")
print(cancel(alias), _ncallbacks())
register(show, "new")
print(_ncallbacks())
''')

    def test_bound_method_matches_fresh_read_of_the_same_receiver(self):
        self.compare('''import atexit

class Action:
    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        print("unexpected receiver equality")
        return True

    def show(self):
        print(self.value)

first = Action(1)
second = Action(2)
atexit.register(first.show)
atexit.register(second.show)
atexit.unregister(first.show)
''')

    def test_equal_callable_family_keeps_distinct_closure_instances(self):
        self.compare('''import atexit

def factory(value):
    def show():
        print(value)
    return show

first, second = factory("first"), factory("second")
atexit.register(first)
atexit.register(second)
atexit.unregister(first)
print(atexit._ncallbacks())
''')

    def test_stream_and_builtin_identity_removal(self):
        self.compare('''import atexit
import sys

atexit.register(sys.stdout.write, "cancelled")
atexit.register(sys.stderr.write, "kept stderr")
atexit.register(print, "cancelled builtin")
atexit.unregister(sys.stdout.write)
atexit.unregister(print)
print("main")
''')

    def test_no_match_and_binding_errors_preserve_argument_effects(self):
        self.compare('''import atexit

def mark(value):
    print("argument", value)
    return value

print(atexit.unregister(mark(3)))
print(atexit.unregister(print))
try:
    atexit.unregister(mark(1), mark(2))
except TypeError as error:
    print(str(error))
try:
    atexit.unregister(func=mark(4))
except TypeError as error:
    print(str(error))
''')

    def test_unregister_during_shutdown_does_not_change_the_snapshot(self):
        self.compare('''import atexit

def older():
    print("older")

def newest():
    atexit.unregister(older)
    print("count", atexit._ncallbacks())

atexit.register(older)
atexit.register(newest)
''')
