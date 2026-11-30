"""Large integer products, squares and repeated decimal conversion, compared with CPython."""
import unittest

from test_native_bigint_large_parsing import compare_modes_bigint


class NativeBigintLargeProductTests(unittest.TestCase):
    def test_products_of_all_sizes_match_cpython(self):
        source = '''import sys
sys.set_int_max_str_digits(0)
M = (1 << 61) - 1
def power(base, exponent):
    result = 1
    while exponent:
        if exponent & 1:
            result *= base
        base *= base
        exponent >>= 1
    return result
def show(label, value):
    bits = value.bit_length()
    print(label, bits, value % M, value % 998244353, value & ((1 << 64) - 1), value >> max(bits - 64, 0))
# Odd and even limb counts around the schoolbook and Karatsuba boundaries.
for words in [1, 2, 3, 7, 39, 40, 41, 79, 80, 81, 159, 160, 161, 333]:
    a = power(3, words * 20 + 1) | (1 << (32 * words - 1))
    b = power(7, words * 11 + 5) - words
    show("mixed", a * b)
    show("square", a * a)
    show("negative", (-a) * b)
    show("unbalanced", a * (b * b * b + 1))
# Operands beyond the transform threshold, with every limb at its maximum.
full = (1 << 420000) - 1
show("full_square", full * full)
show("full_product", full * ((1 << 400032) - 3))
spread = power(3, 270000)
other = power(5, 180000) + 12345
show("spread_square", spread * spread)
show("spread_product", spread * other)
show("spread_negative", -spread * other)
show("long_short", spread * (other % (1 << 4000)))
print(spread * other // other == spread, (spread * other) % spread)
# Decimal conversions reuse cached powers across sizes and directions.
texts = []
for size in [120000, 50, 4000, 120001, 9, 60000]:
    value = power(13, size) - size
    text = str(value)
    texts.append(text)
    print(size, len(text), text[:15], text[-15:], int(text) == value)
print(sum(int(text) % 1000000007 for text in reversed(texts)))
'''
        compare_modes_bigint(self, source)


if __name__ == '__main__':
    unittest.main()
