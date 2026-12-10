"""Constructor calls validate the return only after __init__ has run."""

import shutil
import unittest

from py2fastrust import TranspileOptions, transpile
from tests import test_native_frame_splits as support


MIXED_RETURNS = """effects = []

class Plan:
    def __init__(self, mode):
        effects.append(mode)
        self.mode = mode
        if mode == 1:
            return True
        if mode == 2:
            return [7]
        if mode == 3:
            raise ValueError('initializer failed')

print(Plan(0).mode)
alias = Plan
for mode in [1, 2, 3, 0]:
    try:
        print(alias(mode).mode)
    except (TypeError, ValueError) as error:
        print(str(error))
normal = Plan(0)
print(normal.__init__(1), normal.mode)
print(effects)

published = []
class Publish:
    def __init__(self):
        self.number = 17
        published.append(self)
        return 'bad'

try:
    Publish()
except TypeError as error:
    print(error)
print(published[0].number)
"""

UNCAUGHT_RETURN = """class Plan:
    def __init__(self):
        return 1

def construct():
    return Plan()

construct()
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class InitializerReturnExecutionTests(unittest.TestCase):
    exercise = support.SplitExecutionTests.exercise

    def test_captured_initializer_returns_are_checked_after_effects(self):
        self.exercise(MIXED_RETURNS)

    def test_constructor_error_has_the_callers_traceback(self):
        self.exercise(UNCAUGHT_RETURN)

    def test_type_name_limit_in_linked_constructor(self):
        name = '猫' * 67
        source = f"""from math import *

class {name}:
    pass

class Plan:
    def __init__(self):
        return {name}()

try:
    Plan()
except TypeError as error:
    print(error)
"""
        self.exercise(source)


class InitializerReturnLayoutTests(unittest.TestCase):
    def test_known_none_keeps_the_constructor_fast_path(self):
        result = transpile("""class Plain:
    def __init__(self):
        self.field = 7
        return None

print(Plain().field)
""", TranspileOptions(license='none'))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('class_initializer_result_error', result.rust_source)
