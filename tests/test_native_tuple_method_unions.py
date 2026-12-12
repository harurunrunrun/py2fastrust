"""tuple.count/index on a union of tuple layouts (#619)."""
import unittest

from test_native_exception_handlers import compare


VALUES = '''dp = {(0,)*3: 0}
for _ in range(2):
    nxt = {}
    for state in dp:
        print(state.count(0), state.index(1) if 1 in state else -1)
        nxt[(1,)*3] = 0
        nxt[tuple(j for j in range(3))] = 0
    dp = nxt
'''


class TupleMethodUnionTests(unittest.TestCase):
    def test_count_and_index_per_layout(self):
        compare(self, VALUES, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
