"""Sibling callable defaults preserve the selected invocation and identity."""

import shutil
import unittest

from py2fastrust import transpile
from tests import test_native_frame_splits as support


ESCAPING = """from math import *

def make(k):
    def adjust(x):
        return floor(x) + k

    def set_offset(value):
        nonlocal k
        k = value

    def run(x, *, use=adjust):
        return use(x), use

    return run, adjust, set_offset

def alternate(x):
    return floor(x) * 2

run1, default1, change1 = make(2)
run2, default2, change2 = make(20)
change1(7)
value1, used1 = run1(3.5)
value2, used2 = run2(3.5)
value3, used3 = run1(3.5, use=alternate)
print(value1, used1 is default1, value2, used2 is default2, used1 is used2)
print(value3, used3 is alternate)

class Offset:
    def __init__(self, bias):
        self.bias = bias

    def make(self):
        def adjust(x):
            return self.bias + floor(x)
        def run(x, use=adjust):
            return use(x)
        return run

offset = Offset(30)
callback = offset.make()
offset.bias = 40
print(callback(3.5))
"""

DEFINITION_ORDER = """def make(flag):
    def later():
        print('later default')
        return 4
    if flag:
        def adjust(value):
            return value + 1
    def run(use=adjust, x=later()):
        return use(x)
    return run()

for flag in [False, True]:
    try:
        print(make(flag))
    except UnboundLocalError as error:
        print(error)
"""

REPEATED_CALLERS = """def make(k):
    def adjust(x):
        return x + k
    results = []
    for i in range(2):
        def run(x, use=adjust, offset=i):
            return use(x) + offset
        results.append(run)
    return results

first, second = make(2)
print(first(3), second(3), first is second)
"""


class SiblingCallableDefaultBoundaryTests(unittest.TestCase):
    def test_actual_environment_cycle_remains_positioned(self):
        result = transpile("""def make():
    callbacks = []
    def run():
        return len(callbacks)
    callbacks.append(run)
    return run

print(make()())
""")
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 1)
        self.assertIn('cycle', result.diagnostics[0].message)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SiblingCallableDefaultTests(unittest.TestCase):
    exercise = support.SplitExecutionTests.exercise

    def test_escaping_default_uses_its_own_environment(self):
        self.exercise(ESCAPING)

    def test_failed_lookup_precedes_later_defaults(self):
        self.exercise(DEFINITION_ORDER)

    def test_repeated_definition_keeps_its_other_defaults(self):
        self.exercise(REPEATED_CALLERS)
