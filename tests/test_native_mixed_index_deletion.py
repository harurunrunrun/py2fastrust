"""Indexed deletion uses the chosen container's key and mutation protocols."""

import shutil
import unittest

from py2fastrust import transpile
from tests import test_native_frame_splits as support


LIST_OR_DICT = """def choose(dense):
    print('receiver')
    return [7, 9] if dense else {0: 8, 'name': 10}

def key(value):
    print('key', value)
    return value

def receiver(owner):
    print('deletion receiver')
    return owner

def discard(owner, value):
    try:
        del receiver(owner)[key(value)]
    except TypeError as error:
        print('TypeError', str(error))
    except IndexError as error:
        print('IndexError', str(error))
    except KeyError as error:
        print('KeyError', str(error))

for dense in [False, True]:
    current = choose(dense)
    alias = current
    discard(current, 0)
    discard(current, 'name')
    discard(current, 3)
    discard(current, None)
    discard(current, [])
    print(alias)
    nearby = [10, 'live']
    selected = nearby if dense else {0: 8}
    del selected[0]
    print(nearby[0])
"""

BUFFER_OR_DICT = """from array import array
for dense in [False, True]:
    current = array('h', [5, 9]) if dense else {-1: 7, 'last': 11}
    alias = current
    del current[-1]
    try:
        del current['last']
    except TypeError as error:
        print(str(error))
    print(alias)
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class MixedIndexDeletionTests(unittest.TestCase):
    exercise = support.SplitExecutionTests.exercise

    def test_list_and_dict_keep_their_key_rules(self):
        self.exercise(LIST_OR_DICT)

    def test_array_and_dict_use_the_correct_storage(self):
        self.exercise(BUFFER_OR_DICT)

    def test_source_instance_key_needs_a_positioned_adapter(self):
        result = transpile("""class Key:
    pass

owner = [3] if input() else {0: 8}
del owner[Key()]
""")
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line, 5)
        self.assertIn('__index__', result.diagnostics[0].message)
