"""A defaultdict can invoke its captured source class as a factory."""

import shutil
import unittest

from tests import test_native_frame_splits as support


ALIASED_CLASS = """from collections import defaultdict

class Visit:
    def __init__(self, score=7):
        print('construct Visit', score)
        self.score = score

class Other:
    def __init__(self):
        print('construct Other')
        self.score = 11

alias = Visit
ledger = defaultdict(alias)
alias = Other
first = ledger[4]
second = ledger[5]
print(first.score, second.score, first is ledger[4], first is second)
print(ledger.default_factory is Visit)
ledger.default_factory = alias
print(ledger[6].score, ledger.default_factory is Other)

def make_visit():
    return Visit(19)

for use_function in [False, True]:
    chosen = make_visit if use_function else alias
    table = defaultdict(chosen)
    print(table[8].score)
"""

INVALID_SIGNATURE = """from collections import defaultdict

class NeedsScore:
    def __init__(self, score):
        print('initializer entered')
        self.score = score

ledger = defaultdict(NeedsScore, {2: 8})
print(ledger[2], ledger.default_factory is NeedsScore)
try:
    ledger[4]
except TypeError as error:
    print(error)
print(len(ledger), 4 in ledger)
"""

INITIALIZER_EFFECTS = """from collections import defaultdict

class State:
    def __init__(self):
        self.calls = 0

state = State()

class Visit:
    def __init__(self):
        state.calls += 1
        print('attempt', state.calls)
        if state.calls == 1:
            raise ValueError('retry')
        self.score = state.calls

ledger = defaultdict(Visit)
for _ in range(3):
    print('before', state.calls)
    try:
        print(ledger[4].score)
    except ValueError as error:
        print(error, 4 in ledger)
    print('after', state.calls)
print(len(ledger))
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class DefaultdictClassFactoryTests(unittest.TestCase):
    exercise = support.SplitExecutionTests.exercise

    def test_class_alias_and_factory_replacement(self):
        self.exercise(ALIASED_CLASS)

    def test_invalid_constructor_is_rejected_only_on_missing_lookup(self):
        self.exercise(INVALID_SIGNATURE)

    def test_raising_initializer_keeps_effects_and_allows_retry(self):
        self.exercise(INITIALIZER_EFFECTS)
