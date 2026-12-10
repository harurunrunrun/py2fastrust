"""Shared predicate iterators preserve CPython's lazy take/drop transitions."""
import unittest

from test_native_exception_handlers import compare


TRANSITIONS = '''from itertools import takewhile, dropwhile, filterfalse

seen = []

def predicate(value):
    seen.append(value)
    return value >= 3

source = iter([8, 4, 2, 5])
taken = takewhile(predicate, source)
alias = taken
print(seen, isinstance(alias, takewhile), isinstance(alias, filter))
print(next(alias), next(taken), next(alias, -1), next(taken, -1))
print(next(source), seen)

seen.clear()
source2 = iter([8, 4, 2, 5, 1])
dropped = dropwhile(predicate, source2)
print(isinstance(dropped, dropwhile), isinstance(dropped, takewhile))
print(next(dropped), next(source2), list(dropped), seen)

filtered = filterfalse(None, [0, 5, 0])
print(isinstance(filtered, filterfalse), isinstance(filtered, filter), list(filtered))
'''


FAILURES = '''from itertools import takewhile, dropwhile

def predicate(value):
    if value == 2:
        raise StopIteration("predicate")
    return value > 0

take = takewhile(predicate, [1, 2, 3])
drop = dropwhile(predicate, [1, 2, 3, -1])
print(next(take), next(take, -99), next(take))
print(next(drop, -99), next(drop))
print(next(takewhile(None, ()), -3), next(dropwhile(None, ()), -4))
for cursor in (takewhile(None, [1]), dropwhile(None, [1])):
    try:
        next(cursor)
    except TypeError as error:
        print(error)
'''


class NativeItertoolsPredicateLimits(unittest.TestCase):
    def test_lazy_state_and_shared_source(self):
        compare(self, TRANSITIONS, '', integers=('i64', 'bigint'))

    def test_failure_keeps_the_latch_unset(self):
        compare(self, FAILURES, '', integers=('i64', 'bigint'))
