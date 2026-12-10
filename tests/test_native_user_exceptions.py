"""Source exception subclasses, initializers and instance fields."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeUserExceptionTests(unittest.TestCase):
    def test_handlers_follow_the_source_hierarchy(self):
        compare(self, '''class ConfigError(Exception):
    """Raised for bad settings."""
class MissingSetting(ConfigError):
    pass
class Unknown(LookupError):
    ...
def load(name):
    if name == "":
        raise MissingSetting("name is empty")
    if name.startswith("?"):
        raise Unknown(name, len(name))
    if name == "!":
        raise MissingSetting
    return name.upper()
for item in ["port", "", "?x", "!"]:
    try:
        print(load(item))
    except ConfigError as error:
        print("config:", error)
    except LookupError as error:
        print("lookup:", error)
print(ConfigError, isinstance(MissingSetting("a"), ConfigError), isinstance(Unknown(), ConfigError))
print(repr(Unknown("k", 2)), str(MissingSetting()), repr(MissingSetting("only")))
''', '')

    def test_builtin_handlers_catch_source_subclasses_and_tracebacks(self):
        compare(self, '''class Done(Exception):
    pass
class Level1(ValueError):
    pass
class Level2(Level1):
    pass
def scan(rows):
    try:
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                if cell < 0:
                    raise Done
    except Done:
        return r, c
    return None
print(scan([[1, 2], [3, -4]]), scan([[5]]))
def descend(n):
    if n == 0:
        raise Level2("bottom")
    return descend(n - 1)
try:
    descend(3)
except (TypeError, Level1) as error:
    print("value family:", error)
try:
    int("nope")
except Level1:
    print("never")
except ValueError as error:
    print("plain value error:", error)
try:
    raise Level1("outer")
finally:
    print("cleanup")
''', '')

    def test_unsupported_exception_classes_stay_positioned(self):
        sources = {
            'class Info(Exception):\n    def __repr__(self):\n        return "info"\nraise Info(1)\n': 1,
            # StopIteration subclasses are implemented (test_native_stop_iteration_subclasses).
            'class Stop2(ArithmeticError):\n    pass\nraise Stop2\n': 1,
            'class E(Exception):\n    pass\nE = ValueError\nraise E\n': 3,
            'class print(Exception):\n    pass\nraise print\n': 1,
        }
        for source, line in sources.items():
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(filename='errors.py', license='none'))
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code, 'E006')
                self.assertEqual(result.diagnostics[0].line, line)

    def test_initializer_fields_are_retained_by_the_caught_instance(self):
        compare(self, '''class CapacityError(ValueError):
    def __init__(self, excess, /):
        self.excess = excess

amount = int(input())
try:
    raise CapacityError(amount) from None
except CapacityError as error:
    print(error.excess, error.args, error.__suppress_context__)
''', '6\n')

    def test_inherited_initializer_uses_original_binding_and_shared_fields(self):
        compare(self, '''class CapacityError(ValueError):
    def __init__(self, items, /, *, offset=0):
        print("initializing", offset)
        self.items = items
        self.size = len(items) + offset

class LimitError(CapacityError):
    pass

items = [1]
failure = LimitError(items, offset=2)
print(failure.items, failure.size, failure.args)
try:
    try:
        raise failure
    except CapacityError as caught:
        caught.items.append(7)
        print(caught.items, caught.size, caught.args)
        raise
except ValueError as caught:
    print(caught.items, caught.size)
print(failure.items, items)
''', '')

    def test_initializer_binding_and_initializer_errors_propagate(self):
        compare(self, '''class ScoreError(ValueError):
    def __init__(self, value=0, /, *, tag=7):
        print("initializer", value)
        if value < 0:
            raise RuntimeError("negative")
        self.score = value + tag

try:
    raise ScoreError from None
except ScoreError as caught:
    print(caught.score, caught.args)
try:
    raise ScoreError(-1)
except RuntimeError as caught:
    print(str(caught))
try:
    raise ScoreError(value=2)
except TypeError as caught:
    print(str(caught))
''', '')

    def test_escaping_initializer_receivers_are_positioned(self):
        result = transpile('''class Info(Exception):
    def __init__(self):
        print(self)
raise Info()
''', TranspileOptions(filename='errors.py', license='none'))
        self.assertFalse(result.success)
        self.assertIn('escaping the receiver', str(result.diagnostics[0]))

    def test_group_split_retains_original_source_exception_payload(self):
        compare(self, '''class CapacityError(ValueError):
    def __init__(self, excess):
        self.excess = excess

failure = CapacityError(6)
try:
    raise ExceptionGroup("errors", [failure, TypeError("type")])
except* CapacityError:
    print("capacity handled")
except* TypeError:
    print("type handled")

try:
    raise failure
except CapacityError as caught:
    print(caught.excess, caught.args)
''', '')


if __name__ == '__main__':
    unittest.main()
