"""Ordinary native classes use the Python C3 precedence of source bases."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class MultipleSourceInheritanceTests(unittest.TestCase):
    def test_diamond_methods_data_and_actual_class_references(self):
        compare(self, '''class Root:
    data = 4
    def mark(self): return 1
class Left(Root):
    pass
class Right(Root):
    data = 8
    def mark(self): return 2
class Join(Left, Right):
    pass
class Child(Join):
    pass
value = Child()
print(value.mark(), value.data, Join.data)
print(Join.__bases__[0] is Left, Join.__bases__[1] is Right)
print(Child.__mro__, Child.__mro__[3] is Right)
print(isinstance(value, Right), issubclass(Child, Right), isinstance(value, Root))
''', '', integers=('i64', 'bigint'))

    def test_plain_instance_with_independent_bases(self):
        compare(self, 'class Base:pass\nclass Other:pass\nclass Child(Base,Other):pass\n'
                      'child=Child()\nprint(type(child).__name__,isinstance(child,Base),isinstance(child,Other))\n', '')

    def test_separate_base_methods_share_the_original_receiver_storage(self):
        compare(self, '''class Left:
    def __init__(self, value):
        self.a = value
    def read(self): return self.a
class Right:
    def set(self, value): self.b = value
    def calculate(self): return self.a + self.b
class Join(Left, Right):
    pass
value = Join(11)
value.set(8)
print(value.read(), value.calculate())
''', '', integers=('i64', 'bigint'))

    def test_declared_nonmethod_shadows_a_later_method(self):
        compare(self, '''class Root:
    def step(self): return 1
class Left(Root): pass
class Right(Root):
    step = 3
class Join(Left, Right): pass
print(Join().step, Join.step)
''', '', integers=('i64', 'bigint'))

    def test_conflicts_and_unproved_layouts_have_positioned_diagnostics(self):
        cases = (
            ('class A: pass\nclass B: pass\nclass L(A,B): pass\nclass R(B,A): pass\nclass C(L,R): pass\n',
             5, 'consistent Python C3'),
            ('class A: pass\nclass C(A,A): pass\n', 2, 'duplicate source base'),
            ("class A: __slots__ = ('x',)\nclass B: pass\nclass C(A,B): pass\n", 1, '__slots__'),
            ('class A: x=1\nclass B: pass\nclass C(A,B): pass\nA.x=2\nprint(C.x)\n',
             4, 'live C3 member lookup'),
            ('class A:\n    def f(self): return super().__init__()\nclass B: pass\nclass C(A,B): pass\nC().f()\n',
             2, 'actual receiver C3 order'),
        )
        for source, line, message in cases:
            with self.subTest(source=source):
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertTrue(any(item.line == line and message in item.message for item in result.diagnostics),
                                result.diagnostics)
