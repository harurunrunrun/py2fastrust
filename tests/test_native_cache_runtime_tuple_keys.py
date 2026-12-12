"""functools.cache keys a runtime-length tuple by its items (#610)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''from functools import cache
@cache
def size(state):
    return len(state)
print(size(tuple(range(3))), size(tuple(range(3))), size(tuple([5])), size.cache_info().hits)
@cache
def total(state, k):
    return sum(state) * k
print(total(tuple([1, 2]), 2), total(tuple([1, 2]), 2), total(tuple([2, 1]), 2), total.cache_info().hits)
'''


class CacheRuntimeTupleKeyTests(unittest.TestCase):
    def test_runtime_tuple_keys(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
