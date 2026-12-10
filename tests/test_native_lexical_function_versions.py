"""A lexical callable alias keeps the function and defaults it evaluated."""
import unittest
from textwrap import dedent

from test_native_exception_handlers import compare


class LexicalFunctionVersionTests(unittest.TestCase):
    def test_alias_keeps_original_scoring_policy(self):
        source=dedent("""
            def solve():
                target, adaptive = map(int, input().split())

                def rank(cost):
                    return cost

                previous = rank
                if adaptive:
                    def rank(cost, reference=target):
                        return abs(cost - reference)

                alternatives = [1, 7]
                print(min(alternatives, key=previous), min(alternatives, key=rank))

            solve()
        """)
        for data in ('6 0\n','6 1\n'):
            with self.subTest(data=data):
                compare(self,source,data)

    def test_closure_reads_latest_binding_of_each_invocation(self):
        compare(self,dedent("""
            def make(version, offset):
                def score(value, add=offset):
                    return value + add
                def current(value):
                    return score(value)
                saved = score
                if version:
                    offset += 10
                    def score(value, add=offset):
                        return value - add
                return saved, current

            first, latest = make(True, 2)
            other, second = make(False, 3)
            print(first(21), latest(21), other(21), second(21))
        """),'')

    def test_default_runs_before_publication(self):
        compare(self,dedent("""
            def choose(flag):
                def rank(value):
                    return value + 1
                def default_value():
                    result = rank(6)
                    print('captured', result)
                    return result
                if flag:
                    def rank(value, add=default_value()):
                        return value + add
                return rank(3)

            print(choose(False), choose(True))
        """),'')
