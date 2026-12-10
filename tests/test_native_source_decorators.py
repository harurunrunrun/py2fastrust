"""Ordinary module decorators preserve Python evaluation and publication order."""
import unittest

from test_native_exception_handlers import compare


STACKED = '''def decoration(delta):
    print("evaluate", delta)

    def apply(fn):
        print("apply", delta)
        return fn

    return apply

def offset(fn):
    print("apply offset")

    def wrapped(x):
        print("wrapped", x)
        return fn(x) + 1

    return wrapped

def default():
    print("default")
    return 4

@decoration(10)
@decoration(20)
@offset
def score(x=default()):
    print("score", x)
    return x * 2

alias = score
print(score(3), alias(5))

def constant(fn):
    return 17

@constant
def replacement():
    return 200

print(replacement)
'''


FAILURES = '''def version(x):
    return x + 1

def reject(fn):
    print("reject")
    raise ValueError("failed decorator")

def make_outer():
    print("evaluate outer")

    def outer(fn):
        print("apply outer")
        return fn

    return outer

try:
    @make_outer()
    @reject
    def version(x):
        return x + 50
except ValueError as error:
    print(error)

print(version(5))
'''


class NativeSourceDecoratorsTests(unittest.TestCase):
    def test_stacked_factories_and_replacement_value(self):
        compare(self, STACKED, '', integers=('i64', 'bigint'))

    def test_failing_decorator_leaves_an_existing_binding(self):
        compare(self, FAILURES, '', integers=('i64', 'bigint'))
