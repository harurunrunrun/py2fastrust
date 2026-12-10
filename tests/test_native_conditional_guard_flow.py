"""Optional bindings narrow inside original conditional expressions."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

from test_native_exception_handlers import compare
from test_native_sortedcontainers import run


class NativeConditionalGuardTests(unittest.TestCase):
    def test_optional_index_and_container_in_value_and_truth_contexts(self):
        compare(self, '''def selected(values=None, index=None):
    answer = 0 if index is None else index
    if (values[answer] == 7 if values is not None else False):
        print("found")
    print(3 if values is None else values[answer])

selected()
selected([7, 8])
selected([7, 8], 1)
''', '')

    def test_proved_single_arm_keeps_the_test_effect(self):
        compare(self, '''def event():
    print("test")
    return None

def selected(value=None):
    fallback = 7 if value is None else value[0]
    return 9 if event() else fallback

print(selected())
''', '')

    def test_literal_guard_skips_an_unreachable_expression(self):
        compare(self, '''class Marker:
    pass

def selected():
    if (True if True else missing_condition()):
        return 3 if True else missing_value()
    return 4

print(selected())
''', '')

    def test_default_sorted_slice_after_removing_an_element(self):
        library = Path(__file__).resolve().parents[1] / 'py2fastrust/vendor/sortedcontainers'
        for class_name in ('SortedList', 'SortedSet'):
            with self.subTest(class_name=class_name):
                source = f'''from sortedcontainers import {class_name}
sites = {class_name}([1, 3, 5])
sites.pop(0)
print(list(sites.islice()), list(sites.islice(0, len(sites))))
'''
                expected = subprocess.run([sys.executable, '-S', '-c', source],
                                          env={**os.environ, 'PYTHONPATH': str(library)},
                                          capture_output=True, text=True, check=True, timeout=60)
                self.assertEqual(expected.stdout, '[3, 5] [3, 5]\n')
                for integer, optimized, code, stdout in run(self, source, ''):
                    with self.subTest(integer=integer, optimized=optimized):
                        self.assertEqual((code, stdout), (0, expected.stdout))
