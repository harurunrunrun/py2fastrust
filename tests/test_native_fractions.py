"""Exact native Fraction construction, arithmetic and ordering."""
import unittest

from test_native_exception_handlers import compare


class NativeFractionsTests(unittest.TestCase):
    def test_constructor_arithmetic_and_storage(self):
        compare(self, '''from fractions import Fraction

print(Fraction(2, 3) + Fraction(1, 6))
score = Fraction(denominator=-15, numerator=6)
alias = score
print(score, repr(score), score.numerator, score.denominator, bool(score), bool(Fraction()))
print(isinstance(score, Fraction), alias is score, Fraction(score) is score)
print(Fraction(Fraction(1, 2), Fraction(2, 3)), Fraction(denominator=2))
print(1 + score, 2 - score, 3 * score, 4 / score)
print(-score, +score, abs(score), int(Fraction(-7, 3)), float(Fraction(1, 2)))
print([score, Fraction(True, 3), Fraction(7, None)])
''', '')

    def test_exact_intermediates_in_all_integer_modes(self):
        compare(self, '''import fractions as fr

a = 2**40
b = 2**31
whole = fr.Fraction(a) * fr.Fraction(b)
part = fr.Fraction(1, a) * fr.Fraction(1, b)
print(whole, part, whole * part)
scores = [part, fr.Fraction(1, 5), fr.Fraction(1, 3)]
print(min(scores), max(scores), part < scores[1], whole > 1)
print(fr.Fraction(1, a) + fr.Fraction(1, b))
print(fr.Fraction(0.1), fr.Fraction(0.1) == 0.1, fr.Fraction(1, 10) < 0.1)
print(part < float("inf"), part == float("nan"), part != float("nan"))
print(fr.Fraction(1, 3) + 0.5, 0.5 - fr.Fraction(1, 8))
''', '')

    def test_caught_binding_and_arithmetic_errors(self):
        compare(self, '''from fractions import Fraction

try:
    Fraction(13, 0)
except ZeroDivisionError as error:
    print(error)
try:
    Fraction(2, 3) / Fraction()
except ZeroDivisionError as error:
    print(error)
try:
    Fraction(1.0, 2)
except TypeError as error:
    print(error)
try:
    Fraction(float("nan"))
except ValueError as error:
    print(error)
try:
    Fraction(float("inf"))
except OverflowError as error:
    print(error)
''', '')
