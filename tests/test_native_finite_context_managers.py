"""A single typed with-body can run under several source managers."""
import unittest

from test_native_exception_handlers import compare


class FiniteContextManagerTests(unittest.TestCase):
    def test_reported_manager_choice(self):
        source = '''class Trial:
    def __enter__(self):
        return 1
    def __exit__(self, kind, value, trace):
        pass

class Fallback:
    def __enter__(self):
        return 2
    def __exit__(self, kind, value, trace):
        pass

choice = Trial() if int(input()) else Fallback()
with choice as score:
    print(score)
'''
        for line in ('0\n', '1\n'):
            with self.subTest(stdin=line):
                compare(self, source, line)

    def test_exit_keeps_the_entered_receiver_after_source_rebinding(self):
        compare(self, '''class Number:
    def __enter__(self):
        return 3
    def __exit__(self, kind, value, trace):
        print("exit number")

class Word:
    def __enter__(self):
        return "word"
    def __exit__(self, kind, value, trace):
        print("exit word")

def use(flag):
    manager = Number() if flag else Word()
    with manager as result:
        manager = Word() if flag else Number()
        print(result)
        return result

print(use(0), use(1))
''', '')

    def test_exception_truth_only_runs_for_the_selected_manager(self):
        compare(self, '''class Decision:
    def __bool__(self):
        print("decide")
        return True

class Suppress:
    def __enter__(self):
        pass
    def __exit__(self, kind, value, trace):
        print("suppress")
        return Decision()

class Propagate:
    def __enter__(self):
        pass
    def __exit__(self, kind, value, trace):
        print("propagate")

def use(flag, fail):
    manager = Suppress() if flag else Propagate()
    try:
        with manager:
            if fail:
                raise ValueError("body")
        print("continue")
    except ValueError as error:
        print(str(error))

use(1, 0)
use(1, 1)
use(0, 1)
''', '')

    def test_nested_choices_unwind_only_managers_entered_successfully(self):
        compare(self, '''class First:
    def __enter__(self):
        print("enter first")
    def __exit__(self, kind, value, trace):
        print("exit first")

class Second:
    def __enter__(self):
        print("enter second")
    def __exit__(self, kind, value, trace):
        print("exit second")

class Failure:
    def __enter__(self):
        print("fail enter")
        raise ValueError("failed")
    def __exit__(self, kind, value, trace):
        print("wrong exit")

def use(flag):
    outer = First() if flag else Second()
    inner = Second() if flag else Failure()
    try:
        with outer, inner:
            print("body")
    except ValueError as error:
        print(str(error))

use(0)
use(1)
''', '')

    def test_cleanup_error_retains_original_body_exception(self):
        compare(self, '''class First:
    def __enter__(self):
        return 3
    def __exit__(self, kind, value, trace):
        raise LookupError("cleanup")

class Second:
    def __enter__(self):
        return 4
    def __exit__(self, kind, value, trace):
        pass

manager = First() if int(input()) else Second()
with manager:
    raise ValueError("body")
''', '1\n')

    def test_exit_truth_error_retains_original_body_exception(self):
        compare(self, '''class Decision:
    def __bool__(self):
        raise LookupError("truth")

class First:
    def __enter__(self):
        pass
    def __exit__(self, kind, value, trace):
        return Decision()

class Second:
    def __enter__(self):
        pass
    def __exit__(self, kind, value, trace):
        pass

manager = First() if int(input()) else Second()
with manager:
    raise ValueError("body")
''', '1\n')

    def test_continue_break_and_loop_else_keep_selected_exit(self):
        compare(self, '''class First:
    def __enter__(self):
        return 1
    def __exit__(self, kind, value, trace):
        print("first")

class Second:
    def __enter__(self):
        return 2
    def __exit__(self, kind, value, trace):
        print("second")

for step in range(3):
    manager = First() if step == 0 else Second()
    with manager as score:
        print(score)
        if step == 0:
            continue
        break
else:
    print("wrong else")
print("after")
''', '')
