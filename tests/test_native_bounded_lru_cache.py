"""Bounded functools.lru_cache follows CPython's eviction and wrapper counters."""
import unittest

from test_native_exception_handlers import compare


PROGRAM = '''from functools import lru_cache

@lru_cache(maxsize=32)
def affinity(a, b):
    return (a ^ b).bit_count()

print(affinity(3, 5))

@lru_cache(2, typed=False)
def rank(a, b=0):
    print("miss", a, b)
    if a < 0:
        raise ValueError("negative")
    return a + b

print(rank(1), rank(2), rank(1), rank(3), rank(2))
print(rank(2, b=0), rank(2, b=0), rank(b=0, a=2))
for _ in range(2):
    try:
        rank(-1)
    except ValueError:
        print("recovered")
print(rank.cache_info().hits, rank.cache_info().misses, rank.cache_info().maxsize, rank.cache_info().currsize)
rank.cache_clear()
print(rank.cache_info().hits, rank.cache_info().misses, rank.cache_info().currsize, rank(2))

calls = []
@lru_cache(1)
def recursive(n):
    calls.append(n)
    if len(calls) == 1:
        return recursive(n) + 1
    return n

print(recursive(7), recursive(7), recursive.cache_info().hits, recursive.cache_info().misses)

@lru_cache(2)
def single_key(n, extra=0):
    print("single-key miss", n)
    return 5

print(single_key(1), single_key(True), single_key(1), single_key(True))

@lru_cache(-2)
def bypass(a):
    print("bypass", a[0])
    return a

values = [7]
print(bypass(values), bypass(values), bypass.cache_info().maxsize, bypass.cache_info().misses)

@lru_cache
def bare(x):
    return x + 1

@lru_cache()
def default(x):
    return x - 1

print(bare(3), bare.cache_info().maxsize, default(3), default.cache_info().maxsize)
'''


class NativeBoundedLruCacheTests(unittest.TestCase):
    def test_eviction_statistics_and_recursion(self):
        compare(self, PROGRAM, '', integers=('i64', 'bigint'))
