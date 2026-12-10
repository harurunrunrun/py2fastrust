"""Typing NewType markers keep the value and provenance of their argument."""

import unittest

from tests import test_native_exception_handlers as execution


class NativeNewTypeTests(unittest.TestCase):
    def test_identity_through_original_bindings_and_integer_parses(self):
        execution.compare(self, """from typing import NewType

Channel = NewType('Channel', int)
saved = Channel
value = 1003
alias = saved(value)
another_alias = alias
print(Channel(value) is value is another_alias)

large = int(input())
other_large = int(input())
small = int(input())
other_small = int(input())
print(saved(large) is large, saved(large) is other_large)
print(saved(small) is other_small, saved(small) is not large)
""", "1003\n1003\n7\n7\n")

    def test_marker_metadata_identity_and_mutable_argument(self):
        execution.compare(self, """import typing

def marker(name, base):
    print("factory", name)
    return typing.NewType(name, base)

make = marker
channel = make("Model.Channel", int)
another = make("Model.Channel", int)
saved = channel
data = [5]

def argument():
    print("argument")
    return data

wrapped = saved(argument())
wrapped.append(9)
print(data, wrapped is data, channel is saved, channel is another)
print(channel, channel.__name__, channel.__qualname__, channel.__module__)
print(channel.__supertype__, callable(channel), isinstance(channel, typing.NewType))
print(make("Model.Scoped", int).__module__)
print(list(map(channel, [3, 6])))
""", "")

    def test_factory_and_marker_binding_errors(self):
        execution.compare(self, """from typing import NewType

def effect():
    print("arg")
    return 7

try:
    NewType("Alias")
except TypeError as error:
    print(str(error))

alias = NewType(name="Good", tp=int)
try:
    alias(effect(), effect())
except TypeError as error:
    print(str(error))
try:
    alias(value=effect())
except TypeError as error:
    print(str(error))
""", "")
