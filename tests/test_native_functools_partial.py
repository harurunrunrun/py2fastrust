"""Stored partial callbacks retain their function and captured arguments."""
import unittest

from test_native_exception_handlers import compare


class FunctoolsPartialTests(unittest.TestCase):
    def test_position_keywords_overrides_and_rebinding(self):
        compare(self, '''from functools import partial

def rank(score, distance=0, *, penalty=0):
    return score - distance - penalty

with_score = partial(rank, 9, penalty=1)
alias = with_score
rank = None
print(with_score(3), alias(2, penalty=5), alias is with_score)
print(list(map(with_score, [4, 7])))
''', '')

    def test_closure_builtins_and_binding_errors(self):
        compare(self, '''import functools

def make(bonus):
    def score(a, b):
        return a + b + bonus
    return functools.partial(score, 8)

callback = make(10)
print(callback(2), make(5)(3))
print(functools.partial(int, base=16)("10"))
try:
    callback()
except TypeError as error:
    print(error)
try:
    functools.partial(0)
except TypeError as error:
    print(error)
''', '')
