"""functools.cache results that are unions of immutable scalars (#600)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''from functools import cache
@cache
def sign(i):
    return (-1) ** i
print(sign(2), sign(3), sign(-1), sign(2), sign.cache_info().hits)
@cache
def pick(i):
    return "s" if i < 0 else (i if i else None)
print(pick(-1), pick(0), pick(4), pick(4), pick.cache_info().misses)
'''


class CacheScalarUnionTests(unittest.TestCase):
    def test_scalar_union_results(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
