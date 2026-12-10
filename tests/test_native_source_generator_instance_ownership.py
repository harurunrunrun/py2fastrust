"""Suspended instance ownership follows the retained class-field graph."""
from textwrap import dedent
import unittest

from py2fastrust import TranspileOptions, transpile

from test_native_exception_handlers import compare


class GeneratorInstanceOwnershipTests(unittest.TestCase):
    def test_independent_class_cycle_does_not_restrict_a_stock_parameter(self):
        compare(self, dedent("""\
            class Ring:
                def __init__(self):
                    self.tail = self

            ring = Ring()
            print(ring.tail is ring)

            class Stock:
                def __init__(self, quantity):
                    self.quantity = quantity

            def reveal(stock):
                yield stock.quantity

            print(list(reveal(Stock(3))))
        """), '')

    def test_owned_cursor_can_retain_an_independent_instance(self):
        compare(self, dedent("""\
            class Ring:
                def __init__(self):
                    self.tail = self

            ring = Ring()
            print(ring.tail is ring)

            class Stock:
                def __init__(self, quantity):
                    self.quantity = quantity

            def reveal(stocks):
                values = iter(stocks)
                yield next(values).quantity
                yield next(values).quantity

            print(list(reveal([Stock(3), Stock(4)])))
        """), '')

    def test_retention_checks_transitive_paths_to_collected_instances(self):
        source = dedent("""\
            class Ring:
                def __init__(self):
                    self.tail = self

            class Root:
                def __init__(self, ring):
                    self.ring = ring

            def reveal(root):
                yield root.ring.tail is root.ring

            print(list(reveal(Root(Ring()))))
        """)
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertIn('owned source generator frame payload', result.diagnostics[0].message)
