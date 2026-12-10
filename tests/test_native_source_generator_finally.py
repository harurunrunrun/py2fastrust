"""Suspended generator cleanup is executed exactly once on each supported exit."""
import unittest

from test_native_exception_handlers import compare


class SourceGeneratorFinallyTests(unittest.TestCase):
    def test_normal_resume_and_explicit_close(self):
        compare(self, '''def moves(label):
    try:
        yield label
    finally:
        print("finally", label)
    print("after", label)

print(list(moves("normal")))
active = moves("closed")
print(next(active))
print(active.close(), active.close(), next(active, -1))
unused = moves("unstarted")
print(unused.close())
''', '')

    def test_explicit_raise_unwinds_and_closes_frame(self):
        compare(self, '''def moves():
    try:
        yield 7
        raise ValueError("finished")
    finally:
        print("cleanup")

stream = moves()
print(next(stream))
try:
    next(stream)
except ValueError as error:
    print(error)
print(next(stream, -1))
''', '')

    def test_throw_executes_finally_and_preserves_original_error(self):
        compare(self, '''def moves():
    try:
        yield 7
    finally:
        print("cleanup")
stream = moves()
print(next(stream))
stream.throw(ValueError("finished"))
''', '')

    def test_close_error_carries_generator_exit_context(self):
        compare(self, '''def moves():
    try:
        yield 7
    finally:
        raise ValueError("cleanup failure")
stream = moves()
print(next(stream))
stream.close()
''', '')
