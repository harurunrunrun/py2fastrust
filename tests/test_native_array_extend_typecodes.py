"""Array extension dispatches on the original typecode of each operand."""

import shutil
import unittest

from tests import test_native_frame_splits as support


SOURCE_ALTERNATIVES = """from array import array
row = array('b', [1])
for action in range(int(input())):
    other = array('h', [2]) if action == 0 else row if action == 1 else array('b', [3])
    try:
        print(row.extend(other))
    except TypeError as error:
        print(error)
    print(row)
"""

RECEIVER_ALTERNATIVES = """from array import array
def destination(wide):
    print('receiver')
    return array('h', [1]) if wide else array('b', [1])

def source(wide):
    print('argument')
    return array('h', [2]) if wide else array('b', [3])

for wide in [False, True]:
    row = destination(wide)
    for other in [False, True]:
        try:
            print(row.extend(source(other)))
        except TypeError as error:
            print(error)
        print(row)
"""


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ArrayExtendTypecodesTests(unittest.TestCase):
    exercise = support.SplitExecutionTests.exercise

    def test_source_typecodes_and_self_extension(self):
        self.exercise(SOURCE_ALTERNATIVES, data='3\n')

    def test_receiver_and_argument_typecodes(self):
        self.exercise(RECEIVER_ALTERNATIVES)
