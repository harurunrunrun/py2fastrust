"""Counter += updates the Counter in place and keeps positive counts (#612)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''from collections import Counter
dp = Counter({(0, 0): 1})
dp += Counter({(1, 1): 2})
print(dp[1, 1], dp)
c = Counter("abca")
alias = c
c += Counter({"a": -2, "z": 3, "q": 0})
print(c, alias is c, alias)
c += {"b": 4}
print(c)
'''


class CounterInplaceAddTests(unittest.TestCase):
    def test_inplace_add(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
