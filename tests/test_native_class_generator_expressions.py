"""Class-body retained generators keep lexical resolution and creation timing."""
import unittest

from test_native_exception_handlers import compare
import test_native_module_linking as linked_modules


class ClassGeneratorExpressionTests(unittest.TestCase):
    def test_outer_iterable_uses_class_scope_and_value_uses_module_scope(self):
        compare(self, '''span = 7
class Schedule:
    span = 2
    results = (span*i for i in range(span))
print(list(Schedule.results))
''', '', integers=('i64', 'i128', 'bigint'))

    def test_outer_evaluates_once_and_inner_reads_live_module_bindings(self):
        compare(self, '''limit = 7
def source(n):
    print('outer', n)
    return range(n)

def inner(n):
    print('inner', n)
    return range(n)

class Schedule:
    limit = 2
    results = (limit+i+j for i in source(limit) for j in inner(limit))
    print('class ready')
limit = 3
print(next(Schedule.results))
limit = 5
print(list(Schedule.results))
''', '', integers=('i64', 'i128', 'bigint'))

    def test_nested_class_and_lambda_keep_qualification_and_cursor_locals(self):
        compare(self, '''span = 7
class Outer:
    span = 11
    class Inner:
        span = 2
        results = (lambda: span+i for i in range(span))

first = next(Outer.Inner.results)
print(first(), first.__qualname__)
second = next(Outer.Inner.results)
print(first(), second())
''', '', integers=('i64', 'i128', 'bigint'))

    def test_implicit_class_cell_retains_the_published_class(self):
        compare(self, '''class Schedule:
    results = (__class__.__name__ for _ in range(1))

saved = Schedule
Schedule = 3
print(list(saved.results))
''', '', integers=('i64', 'i128', 'bigint'))

    def test_imported_class_generator_reads_its_defining_module(self):
        linked_modules.NativeLinkedModuleTests.exercise(self, {
            'main.py': """import schedule
span = 99
print(next(schedule.Schedule.results))
schedule.span = 11
print(next(schedule.Schedule.results))
""",
            'schedule.py': """span = 7
class Schedule:
    span = 2
    results = (span+i for i in range(span))
""",
        })
