"""Optimized-function locals() yields independent, shallow, ordered dictionaries."""
import unittest

from test_native_exception_handlers import compare


class NativeFunctionLocalsTests(unittest.TestCase):
    def test_parameter_and_rebinding(self):
        compare(self, """def score_of(score):
    print(locals()['score'])
score_of(7)

def update(score):
    snapshot = locals()
    score += 1
    print(snapshot['score'], locals()['score'])
update(7)
""", "")

    def test_snapshot_is_shallow_and_conditionally_unbound_slots_are_absent(self):
        compare(self, """def observe(flag, values):
    if flag:
        optional = 42
    alias = (before := 5)
    result = locals()
    values.append(7)
    result['alias'] = 9
    print(result)
    print(alias, before)
    later = locals()
    print(later is result, later['values'] is values)
observe(False, [1])
observe(True, [2])
""", "")

    def test_builtin_alias_and_binding_error(self):
        compare(self, """def show(value):
    get_snapshot = locals
    try:
        get_snapshot(print('argument'))
    except TypeError as error:
        print(str(error))
    print(get_snapshot()['value'])
show(19)
""", "")
