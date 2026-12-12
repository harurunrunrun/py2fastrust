"""itertools.chain(*values) expands its argument at the call (#597)."""
import unittest

from test_native_exception_handlers import compare


REPORTED = '''from itertools import chain
path = [(1, 2), (3, 4)]
print(list(chain(*path)))
'''

SNAPSHOT = '''import itertools
from itertools import chain
rows = [[1, 2], [3]]
c = chain(*rows)
rows.append([9])
rows[0].append(5)
print(list(c))
def gen():
    print("expanding")
    yield "ab"
    yield "c"
d = itertools.chain(*gen())
print("made")
print(list(d), list(chain(*[])), " ".join(map(str, chain(*[(7, 8), [9]]))))
def flat(pairs):
    return [x * 2 for x in chain(*pairs)]
print(flat([(1, 2), (3, 4)]))
'''


class ChainExpandedTests(unittest.TestCase):
    def test_reported_pairs(self):
        compare(self, REPORTED, '', integers=('i64', 'bigint'))

    def test_argument_is_expanded_at_the_call(self):
        compare(self, SNAPSHOT, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
