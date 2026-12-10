"""Native starred handlers split exception groups and preserve traceback structure."""
import re
import unittest
from unittest.mock import patch

from py2fastrust import TranspileOptions, transpile

from test_native_exception_handlers import compare


def group_stderr(text):
    rows = []
    for line in text.splitlines():
        content = re.sub(r'^ +[|] ', '', line)
        if content.startswith('    '):
            continue
        rows.append(line.rstrip())
    return rows


def compare_group(test, source, stdin=''):
    with patch('test_native_exception_handlers.normalized_stderr', group_stderr):
        compare(test, source, stdin)


class NativeExceptionGroupTests(unittest.TestCase):
    def test_reported_capacity(self):
        source = '''amount = int(input())
try:
    if amount > 0:
        raise ExceptionGroup("capacity", [ValueError("width"), TypeError("weight")])
except* ValueError:
    amount -= 1
except* TypeError:
    amount += 2
print(amount)
'''
        compare_group(self, source, '6\n')
        compare_group(self, source, '-4\n')

    def test_nested_subgroup_display_and_finally(self):
        compare_group(self, '''try:
    try:
        raise ExceptionGroup("outer", [ValueError("first"),
              ExceptionGroup("inner", (TypeError("second"), ValueError("third")))])
    except* ValueError as subgroup:
        print(str(subgroup))
    except* TypeError as subgroup:
        print(subgroup)
    else:
        print("unreached")
    finally:
        print("finally")
except Exception:
    print("unreached")
print("done")
''')

    def test_bare_raise_merges_with_unhandled_leaves(self):
        compare_group(self, '''try:
    raise ExceptionGroup("outer", (ValueError("first"),
          ExceptionGroup("inner", [TypeError("second"), IndexError("third")])))
except* ValueError:
    raise
except* TypeError:
    pass
''')

    def test_new_error_and_residual_group_keep_separate_contexts(self):
        compare_group(self, '''try:
    raise ExceptionGroup("outer", [ValueError("first"), TypeError("second"), IndexError("third")])
except* ValueError:
    print("first")
    raise RuntimeError("new")
except* TypeError:
    print("second")
''')

    def test_naked_exception_is_wrapped_and_can_be_reraised(self):
        compare_group(self, '''try:
    try:
        raise ValueError("naked")
    except* ValueError as err:
        print(str(err))
        raise
except ExceptionGroup as err:
    print(err)
''')

    def test_empty_and_invalid_base_exception_members(self):
        compare_group(self, '''try:
    ExceptionGroup("empty", [])
except ValueError as error:
    print(error)
try:
    ExceptionGroup("termination", [BaseException("payload")])
except TypeError as error:
    print(error)
''')

    def test_nested_reraise_projects_only_remaining_children(self):
        compare_group(self, """try:
    raise ExceptionGroup('original', [ValueError('removed'), TypeError('kept'), IndexError('also kept')])
except* Exception:
    try:
        raise
    except* ValueError:
        pass
""")

    def test_original_subgroup_args_report_a_positioned_boundary(self):
        result = transpile("""try:
    raise ExceptionGroup('original', [ValueError('reason')])
except* ValueError as errors:
    print(errors.args)
""", TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 4)
        self.assertIn('ExceptionGroup.args', result.diagnostics[0].message)

    def test_subgroup_derivation_retains_context_suppression_flag(self):
        compare_group(self, """first = ExceptionGroup('original', [ValueError('matched')])
try:
    raise first
except* ValueError as subgroup:
    print(subgroup.__suppress_context__)
second = ExceptionGroup('original', [ValueError('matched')])
try:
    raise second
except* Exception as whole_group:
    print(whole_group.__suppress_context__)
""")
