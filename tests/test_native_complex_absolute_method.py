"""Explicit complex magnitude uses the same native operation as abs."""
from textwrap import dedent
import unittest

from test_native_exception_handlers import compare


class ComplexAbsoluteMethodTests(unittest.TestCase):
    def test_explicit_method_and_source_evaluation(self):
        compare(self, dedent("""\
            point = 3 + 4j
            print(point.__abs__())

            def source():
                print('once')
                return complex(-5, 12)

            print(source().__abs__())
            print(complex(-0.0, 0.0).__abs__())
            print(complex(float('inf'), float('nan')).__abs__())
            try:
                complex(1.6e308, 1.6e308).__abs__()
            except OverflowError as error:
                print(str(error))
        """), '')

    def test_invalid_arguments_preserve_evaluation_order(self):
        compare(self, dedent("""\
            def receiver():
                print('receiver')
                return 1j

            def argument():
                print('argument')
                return 3

            try:
                receiver().__abs__(argument())
            except TypeError as error:
                print(str(error))
            try:
                receiver().__abs__(value=argument())
            except TypeError as error:
                print(str(error))
        """), '')
