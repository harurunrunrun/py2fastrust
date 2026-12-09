"""Sequence patterns capture empty and mixed tuple fields as fresh lists."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class StarredTupleCaptureTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'empty': '''packet = (2, 5)
match packet:
    case (worker, *notes, slot):
        print(worker, notes, slot)
        notes.append('later')
        print(notes, packet)
''',
        'mixed': '''payload = [3]
packet = (2, 'tag', payload, 1, 5)
match packet:
    case (worker, *notes, slot):
        print(worker, notes, slot)
        payload.append(4)
        notes.append(True)
        print(notes, payload)
''',
    }

    def test_empty_capture_can_grow(self):
        self.check('empty')

    def test_mixed_capture_keeps_item_references(self):
        self.check('mixed')
