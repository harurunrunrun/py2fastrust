"""Source abstract base classes have native inheritance and construction checks."""

import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


ESTIMATOR = '''from abc import ABC, abstractmethod

class Vehicle(ABC):
    @abstractmethod
    def estimate(self, weight):
        raise NotImplementedError

class Van(Vehicle):
    def estimate(self, weight):
        return weight // 2

print(Van().estimate(int(input())))
'''


INHERITANCE = '''import abc as protocol

class Base(protocol.ABC):
    @protocol.abstractmethod
    def z(self):
        return 9

    @protocol.abstractmethod
    def a(self):
        return 1

class Partial(Base):
    def a(self):
        return 2

class Full(Partial):
    def z(self):
        return super().z() + 5

for factory in (Base, Partial):
    try:
        factory()
    except TypeError as error:
        print(str(error))

print(Full().a(), Full().z())
'''


ORDER = '''from abc import ABC as Parent, abstractmethod as required

class Pending(Parent):
    def __init__(self):
        print('initializing')

    @required
    def finish(self):
        pass

def argument():
    print('argument evaluated')
    return 42

try:
    Pending(argument())
except TypeError as error:
    print(str(error))
'''


class NativeAbcTests(unittest.TestCase):
    def test_original_estimator_program(self):
        compare(self, ESTIMATOR, '6\n', integers=('i64', 'bigint'))

    def test_inherited_abstract_names_and_concrete_dispatch(self):
        compare(self, INHERITANCE, '', integers=('i64', 'bigint'))

    def test_abstract_check_before_initializer_binding(self):
        compare(self, ORDER, '', integers=('i64', 'bigint'))

    def test_unsupported_metaclass_is_positioned(self):
        source = ESTIMATOR.replace('print(Van().estimate(int(input())))', 'print(type(Van))')
        result = transpile(source, TranspileOptions(license='none'))
        self.assertFalse(result.success)
        self.assertIn('abc.ABCMeta', str(result.diagnostics))
