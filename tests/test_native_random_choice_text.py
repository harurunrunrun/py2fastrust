"""random.choice over str and bytes indexes len(seq) items (#614)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''from random import Random
print(Random(42).choice("UDLR"))
import random
random.seed(5)
print([random.choice("abc") for _ in range(6)], random.choice(b"xyz"))
r = Random(1)
print("".join(r.choice("UDLR") for _ in range(10)))
try:
    r.choice("")
except IndexError as e:
    print(e)
'''


class RandomChoiceTextTests(unittest.TestCase):
    def test_text_and_bytes(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
