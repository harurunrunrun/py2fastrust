"""Builtin singledispatch classes, real wrapper state and call argument binding."""
import unittest

from test_native_exception_handlers import compare


class NativeSingleDispatchTests(unittest.TestCase):
    def test_original_annotated_registration(self):
        compare(self, '''from functools import singledispatch
@singledispatch
def rank(value):
    return 0
@rank.register
def _(value: int):
    return value+1
print(rank(3), rank("x"))
''', '')

    def test_late_registration_replacement_and_builtin_ancestry(self):
        compare(self, '''import functools as ft
from collections import Counter

@ft.singledispatch
def rank(value):
    return "base"

alias = rank
register = alias.register
print(alias(3), alias(True), alias("x"))

@register(int)
def integer(value):
    return "int"

print(rank(3), rank(True), rank("x"), integer(5))

@rank.register(bool)
def boolean(value):
    return "bool"

def second(value):
    return "new"

print(alias(3), alias(True), register(cls=int, func=second) is second, rank(3))
wait = register(dict)

@wait
def dictionary(value):
    return "dict"

print(rank({0: 1}), rank(Counter([0, 1])))
''', '')

    def test_runtime_dispatch_and_wrapper_argument_order(self):
        source = '''from functools import singledispatch

class Other:
    pass

@singledispatch
def rank(value, scale=2):
    return "default"

@rank.register(int)
def integer(value, scale=1):
    return str(value * scale)

@rank.register(bool)
def boolean(value, *, scale=1):
    return str(value)

value = 3 if int(input()) else True
print(rank(value, scale=7), rank(Other()))
try:
    rank(value=3)
except TypeError as error:
    print(error)
'''
        for stdin in ('0\n', '1\n'):
            with self.subTest(stdin=stdin):
                compare(self, source, stdin)
