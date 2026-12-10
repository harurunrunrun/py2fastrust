"""Return and binding flow follow the reachable suite of a literal if."""
import unittest

from test_native_exception_handlers import compare


class NativeLiteralIfReachabilityTests(unittest.TestCase):
    def test_only_reachable_returns_determine_the_scalar_result(self):
        compare(self, """def first():
    if True:
        return 3

def second():
    if False:
        pass
    else:
        return 4

def third():
    if not False:
        return 5
    return 'unreachable'

print(-first(), -second(), -third())
""", "")

    def test_framed_literal_suites_keep_only_reached_statements(self):
        compare(self, """class Score:
    def get(self):
        if not 0:
            return 3
        print('unreachable')
        return 'unreachable'

print(-Score().get())
""", "")

    def test_dead_assignment_still_creates_a_local_symbol(self):
        compare(self, """value = 10
def read():
    if False:
        value = 7
    return value

try:
    read()
except UnboundLocalError as error:
    print(str(error))
print(value)
""", "")

    def test_dynamic_condition_keeps_its_effect_and_both_suites(self):
        compare(self, """def flag():
    print('condition')
    return int(input())

def choose():
    if flag():
        return 5
    return 7

print(-choose(), -choose())
""", "0\n1\n")
