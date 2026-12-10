"""Unlisted slotted instance attributes fail at the original store."""
from textwrap import dedent
import unittest

from test_native_exception_handlers import compare


class SlotWriteErrorTests(unittest.TestCase):
    def test_missing_slot_can_be_caught(self):
        compare(self, dedent("""\
            class Job:
                __slots__ = ('weight',)

                def __init__(self):
                    self.weight = 2

            job = Job()
            try:
                job.priority = 3
                print('unreachable')
            except AttributeError as error:
                print(job.weight, error)
            job.weight = 8
            print(job.weight)
        """), '')

    def test_inherited_slots_and_constructor_errors(self):
        compare(self, dedent("""\
            class Root:
                __slots__ = ('weight',)

            class Leaf(Root):
                __slots__ = ()

                def __init__(self):
                    self.weight = 4

            class Invalid(Root):
                __slots__ = ()

                def __init__(self):
                    self.priority = 3

            try:
                Invalid()
            except AttributeError as error:
                print(error)
            Leaf().priority = 3
        """), '')

    def test_rhs_and_receiver_are_evaluated_in_python_order(self):
        compare(self, dedent("""\
            class Job:
                __slots__ = ()

            def rhs():
                print('rhs')
                return 3

            def receiver():
                print('receiver')
                return Job()

            try:
                receiver().priority: int = rhs()
            except AttributeError as error:
                print(error)
        """), '')
