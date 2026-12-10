"""Keyword and expanded arguments bind to the original super method."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


KEYWORD = '''class Base:
    def quote(self, *, value):
        return value + 1

class Planner(Base):
    def quote(self, value):
        return super().quote(value=value)

print(Planner().quote(4))
'''

STARRED = '''class Base:
    def quote(self, first, second):
        return first + second

class Planner(Base):
    def quote(self, value):
        return super().quote(*(value, value+1))

print(Planner().quote(4))
'''


class SuperArgumentsTests(unittest.TestCase):
    def test_reported_keyword_only_argument(self):
        compare(self, KEYWORD, '')

    def test_reported_fixed_tuple_expansion(self):
        compare(self, STARRED, '')
        result = transpile(STARRED, TranspileOptions(optimize=False))
        self.assertTrue(result.success, result.diagnostics)
        self.assertNotIn('ClassBoundMethod', result.rust_source)

    def test_fixed_tuple_order_and_defaults_with_inherited_receiver(self):
        compare(self, '''def mark(value):
    print(value)
    return value

class Base:
    def call(self, first, text, /, third=2, *, suffix="!"):
        return str(first + third) + text + suffix

class Child(Base):
    def call(self, value):
        return super().call(*(mark(value), mark("item")), suffix=mark("?"))

class Grandchild(Child):
    pass

print(Child().call(4), Grandchild().call(5))
''', '')

    def test_list_expansion_with_keywords_and_multiple_receivers(self):
        compare(self, '''class Base:
    def call(self, a, b=3, *, add=0):
        return a + b + add

class Child(Base):
    def call(self, args):
        return super().call(*args, add=2)

class Grandchild(Child):
    pass

plain = Base().call
print(plain(2), Child().call([4]), Grandchild().call([5, 8]))
''', '')

    def test_literal_keyword_expansion_preserves_origins_and_duplicate_errors(self):
        compare(self, '''def side(value):
    print("value", value)
    return value

class Base:
    def call(self, *, value):
        return value

class Child(Base):
    def call(self, value):
        return super().call(**{"value":side(value)})

    def invalid(self):
        return super().call(value=side(2), **{"value":side(3)})

class Grandchild(Child):
    pass

print(Child().call(4), Grandchild().call(5))
try:
    Child().invalid()
except TypeError as error:
    print(str(error))
''', '')

    def test_expanded_receiver_uses_the_original_type_guard(self):
        compare(self, '''class Base:
    def f(self, value):
        return value + 2

class Mid(Base):
    def f(self, args):
        if isinstance(self, Child):
            return super().f(*args)
        return 1

class Child(Mid):
    pass

print(Mid().f([5]), Child().f([5]))
''', '')
