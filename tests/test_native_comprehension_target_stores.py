"""Comprehension targets preserve ordinary write and unpacking semantics."""

import ast
import shutil
import unittest

from py2fastrust.diagnostics import CompilationError
from py2fastrust.frontend import build_program
from tests import test_native_frame_splits as support


INDEX_STORES = """slots = [0, 0]
alias = slots
position = 99

def key(index):
    print('key', index)
    return index

print([slots[position] for position, slots[key(position)] in enumerate([3, 5])
       if slots[position] > 3])
print(alias, position)
try:
    print([slots[0] for position, slots[key(position)] in [(0, 7), (2, 9)]])
except IndexError as error:
    print(error)
print(alias, position)
"""

ATTRIBUTE_AND_MAPPING_STORES = """class Zone:
    def __init__(self):
        self.selected = 0

zone = Zone()
print([zone.selected for zone.selected in [3, 5]])
print(sorted({zone.selected for zone.selected in [9, 4, 9]}), zone.selected)
mapping = {}
print({mapping[0]: mapping[0] * 10 for mapping[0] in [7, 3]})
print(mapping, zone.selected)
"""

RETAINED_STORES = """slots = [0]
values = (slots[0] for slots[0] in [3, 5] if slots[0] > 3)
print(slots)
print(next(values), slots)
print(list(values), slots)
"""


class ComprehensionTargetScopeTests(unittest.TestCase):
    def test_receiver_and_key_uses_do_not_create_bindings(self):
        unit = build_program("slots=[0]\n"
                             "print([slots[i] for i, slots[i] in [(0, 4)]])\n",
                             'target_scope.py').main
        comprehension = next(node for node in ast.walk(unit.tree) if isinstance(node, ast.ListComp))
        named, indexed = comprehension.generators[0].target.elts
        bindings = {binding.node: binding for binding in unit.bindings}
        receiver = bindings[unit.ordinal(indexed.value)]
        key = bindings[unit.ordinal(indexed.slice)]
        self.assertEqual(receiver.owner, 0)
        self.assertEqual(receiver.role, 'load')
        self.assertEqual(key.owner, unit.scope_for(comprehension).ordinal)
        self.assertEqual(key.owner, bindings[unit.ordinal(named)].owner)

    def test_invalid_targets_follow_cpython_syntax_checks(self):
        for source, detail in (
            ('print([0 for receiver() in [1]])\n', 'cannot assign to function call'),
            ('print([0 for slots[(i := 0)] in [1]])\n', 'cannot rebind assignment expression target'),
        ):
            with self.subTest(source=source):
                with self.assertRaises(CompilationError) as caught:
                    build_program(source, 'target_scope.py')
                self.assertEqual(caught.exception.diagnostic.code, 'E001')
                self.assertEqual(caught.exception.diagnostic.line, 1)
                self.assertIn(detail, caught.exception.diagnostic.message)


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class ComprehensionTargetStoreTests(unittest.TestCase):
    exercise = support.SplitExecutionTests.exercise

    def test_index_stores_in_unpacking_order(self):
        self.exercise(INDEX_STORES)

    def test_attribute_and_mapping_stores_in_eager_comprehensions(self):
        self.exercise(ATTRIBUTE_AND_MAPPING_STORES)

    def test_generator_stores_when_resumed(self):
        self.exercise(RETAINED_STORES)
