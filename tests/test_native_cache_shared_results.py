"""Cached list results are shared by every hit (#615)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''from functools import lru_cache
@lru_cache(maxsize=128)
def scores(n):
    return [n]
a = scores(2)
a[0] = 4
print(scores(2)[0], scores(2) is a, scores(3))
b = scores(3)
b.append(7)
print(scores(3), scores.cache_info().hits)
@lru_cache(maxsize=1)
def small(n):
    return [n]
x = small(1)
small(2)
print(small(1) is x, small(1))
'''


class CacheSharedResultTests(unittest.TestCase):
    def test_shared_results(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
