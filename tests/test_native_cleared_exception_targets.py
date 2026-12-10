"""Exception targets are deleted rather than restoring previous names."""

import unittest

from tests import test_native_stdio as support


class ClearedExceptionTargetTests(unittest.TestCase):
    setUpClass = classmethod(support.NativeStdioTests.setUpClass.__func__)
    tearDownClass = classmethod(support.NativeStdioTests.tearDownClass.__func__)
    compile = support.NativeStdioTests.compile
    differential = support.NativeStdioTests.differential

    def test_module_and_function_binding_are_only_cleared_when_caught(self):
        self.differential('''label = 3
enabled = int(input())
try:
    if enabled:
        raise ValueError("bad")
except ValueError as label:
    print(str(label))
try:
    print(label)
except NameError:
    print("module cleared")

def check(enabled):
    label = 7
    try:
        if enabled:
            raise ValueError("local")
    except ValueError as label:
        print(str(label))
    try:
        print(label)
    except UnboundLocalError:
        print("local cleared")

check(enabled)
''', inputs=(b'0\n', b'1\n'), profiles=(False,True))

    def test_cleared_before_finally_runs_on_return_and_raise(self):
        self.differential('''label = 3

def check(returns):
    global label
    try:
        raise ValueError("bad")
    except ValueError as label:
        if returns:
            return str(label)
        raise TypeError("handler error")
    finally:
        try:
            print(label)
        except NameError:
            print("cleared before finally")

print(check(True))
label = 4
try:
    print(check(False))
except TypeError as error:
    print(str(error))
''', profiles=(False,True))
