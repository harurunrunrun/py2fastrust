"""Generators execute nested function definitions at their source position."""
import unittest

from test_native_exception_handlers import compare


class SourceGeneratorNestedFunctionTests(unittest.TestCase):
    def test_closed_over_parameters_follow_each_generator_frame(self):
        compare(self, '''def candidates(seed):
    def score(i):
        return seed + i
    yield score(3)
    seed += 2
    yield score(3)

left = candidates(2)
right = candidates(10)
print(next(left), next(right), next(left), next(right))
''', '')

    def test_definition_default_runs_on_resume_and_is_kept(self):
        compare(self, '''def record(value):
    print("default", value)
    return value

def candidates(seed):
    yield seed
    seed += 1
    def score(i=record(seed)):
        return seed + i
    yield score()
    seed += 1
    yield score()

stream = candidates(2)
print("created")
print(next(stream))
print("paused")
print(next(stream), list(stream))
''', '')
