"""Reading function annotations evaluates original expressions once on success."""
import unittest

from test_native_exception_handlers import compare


class FunctionAnnotationTests(unittest.TestCase):
    def test_late_definition_order_and_shared_dictionary(self):
        compare(self, '''events = []
marker = "early"

def annotation(name):
    events.append(name)
    return marker

def rank(item: annotation("item"), /, *, key: annotation("key")) -> annotation("return"):
    return item

print("defined", events)
marker = "late"
saved = rank.__annotations__
print(saved, events, saved is rank.__annotations__)
saved["extra"] = "inserted"
print(rank.__annotations__)
''', '')

    def test_failure_retries_without_caching(self):
        compare(self, '''steps = []
ready = False

def annotation():
    steps.append(1)
    if not ready:
        raise ValueError("not ready")
    return int

def rank(value: annotation()):
    return value

try:
    rank.__annotations__
except ValueError as error:
    print(error, steps)

ready = True
print(len(rank.__annotations__), len(rank.__annotations__), steps)
''', '')

    def test_future_annotations_store_source_strings(self):
        compare(self, '''from __future__ import annotations

def rank(value: missing()) -> tuple[int, str]:
    return value

print(rank.__annotations__, rank.__annotations__ is rank.__annotations__)
''', '')
