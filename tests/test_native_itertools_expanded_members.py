"""Expand original arguments into typed itertools consumers."""
from textwrap import dedent
import unittest

from test_native_exception_handlers import compare


class ExpandedItertoolsMemberTests(unittest.TestCase):
    def test_product_of_fixed_and_variable_rank(self):
        source=dedent("""
            from itertools import product

            rows = [[1, 2], [3, 4]]
            print(list(product(*rows)))
            pair = ([1, 2], [3, 4])
            print(list(product(*pair)))
            if int(input()):
                rows.append([5])
            print(list(product(*rows)))
            print(list(product(*rows, repeat=0)))
            print(list(product(*rows, repeat=2))[:3])
        """)
        for flag in ('0\n','1\n'):
            with self.subTest(flag=flag):
                compare(self,source,flag)

    def test_product_pool_snapshot_and_empty_expansion(self):
        compare(self,dedent("""
            from itertools import product
            rows = [[1, 2], [3]]
            result = product(*rows)
            rows[0].append(4)
            rows.append([5])
            print(list(result))
            print(list(product(*[])))
        """),'')

    def test_groupby_key_and_iterable_from_fixed_tuple(self):
        compare(self,dedent("""
            from itertools import groupby

            args = ([1, 1, 2], None)
            for key, group in groupby(*args):
                print(key, list(group))

            def parity(value):
                print('key', value)
                return value % 2

            args = ([1, 3, 2, 5], parity)
            print([(key, list(group)) for key, group in groupby(*args)])
        """),'')
