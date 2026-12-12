"""Bound int binary methods (``bit.__and__``) behave like their operators (#591)."""
import unittest

import test_native_class_iterators as execution

CASES = {
    'sort_key': 'bit = 2\na = [3, 0, 2, 1]\na.sort(key=bit.__and__)\nprint(a)\n',
    'calls': ('b = 6\nf = b.__and__\ng = b.__rsub__\n'
              'print(f(3), g(10), b.__add__(1), b.__truediv__(4), b.__rfloordiv__(-13), b.__mod__(-4))\n'
              'print(list(map(b.__lshift__, [0, 1, 2])), sorted([5, 1, 3], key=(1).__xor__))\n'
              'print(True.__or__(False), True.__and__(3), b.__xor__(True))\n'),
    'zero_division': 'f = (5).__floordiv__\nprint("before")\nprint(f(0))\n',
    'arity': 'f = (5).__and__\nprint("before")\nprint(f())\n',
    'keyword': 'f = (5).__and__\nprint("before")\nprint(f(other=1))\n',
}


class NativeIntOperatorMethodTests(unittest.TestCase):
    cases = CASES
    check = execution.IteratorExecutionTests.check

    def test_bound_methods_match_operators(self):
        for name in CASES:
            with self.subTest(name=name):self.check(name)


if __name__ == '__main__':unittest.main()
