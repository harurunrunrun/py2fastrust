"""Canonical string formatter instances use typed native fields."""
from textwrap import dedent
import unittest

from tests.test_native_exception_handlers import compare


class StandardStringFormatterTests(unittest.TestCase):
    def test_template_substitution_and_malformed_fields(self):
        compare(self, dedent("""\
            from string import Template
            print(Template('gain=$score').substitute(score=7))
            print(Template('$A-${score}-$$').substitute(A='x', score=7))
            print(Template('$missing-${}-$$').safe_substitute(score=7))
            try:
                print(Template('start\\r\\n bad $ ').substitute(score=7))
            except ValueError as error:
                print(error)
            try:
                print(Template('$missing').substitute(score=7))
            except KeyError as error:
                print(error)
        """), '')

    def test_formatter_routes_fields_through_native_specs(self):
        compare(self, dedent("""\
            from string import Formatter as Factory
            formatter = Factory()
            print(formatter.format('gain={score:02}', score=7))
            print(formatter.format('{{limits}} {0:0{width}d}:{1!r}', 7, 'a\\nb', width=5))
        """), '')
