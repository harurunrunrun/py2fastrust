"""Typed vars views keep the source instance alive and observe live changes."""
from textwrap import dedent
import unittest

from test_native_exception_handlers import compare


class NativeInstanceNamespaceTests(unittest.TestCase):
    def test_default_instance_dict_lookup(self):
        compare(self, dedent("""\
            class Move:
                def __init__(self):
                    self.cost = 7

            print(vars(Move())["cost"])
        """), '')

    def test_view_reads_current_instance_values_and_absence(self):
        compare(self, dedent("""\
            class Move:
                default = 15
                def __init__(self):
                    self.cost = 7

            move = Move()
            view = vars(move)
            move.cost = 9
            print(view['cost'])
            del move.cost
            try:
                print(view['cost'])
            except KeyError as error:
                print(error)
            try:
                print(view['default'])
            except KeyError as error:
                print(error)
        """), '')

    def test_slotted_instance_has_no_default_namespace(self):
        compare(self, dedent("""\
            class Move:
                __slots__ = ()

            try:
                print(vars(Move()))
            except TypeError as error:
                print(error)
        """), '')
