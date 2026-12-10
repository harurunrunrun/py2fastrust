"""Captured text methods and class descriptors use CPython's call protocol."""

import shutil
import unittest

from tests import test_native_class_iterators as execution


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class TextPredicateCallableTests(unittest.TestCase):
    check = execution.IteratorExecutionTests.check
    cases = {
        'captured': '''s = '42'
decimal = s.isdigit
s = 'answer'
binary = b'42'.isdigit
print(decimal(), binary(), s.isdigit())
def run(call):
    return call()
print(run(decimal), run(binary))
''',
        'descriptor': '''check = str.isdigit
alpha = bytes.isalpha
print(str.isdigit('42'), check('wrong'), alpha(b'A'))
print(list(map(check, ['42', 'wrong'])))
for word in [4, '4']:
    try:
        print(check(word, unknown=True))
    except TypeError as error:
        print(str(error))
try:
    check()
except TypeError as error:
    print(str(error))
''',
        'unicode': '''check = '٤٢'.isdecimal
print(check(), str.isdigit('²'), str.isalpha('界'))
''',
        'invalid': '''def number():
    print('argument')
    return 3
try:
    '42'.isdigit(number())
except TypeError as error:
    print(str(error))
try:
    b'42'.isdigit(number())
except TypeError as error:
    print(str(error))
try:
    '42'.isalpha(value=number())
except TypeError as error:
    print(str(error))
''',
        'captured_search': '''text = 'LRR'
find = text.find
text = 'L'
binary = b'LRL'.rfind
print(find('R', 2), binary(76), str.rfind('LRR', 'R'))
print(list(map(find, ['R', 'X'])))
lookup = bytes.index
print(lookup(b'LRR', 82, -2))
''',
        'invalid_search': '''search = str.index
try:
    search(b'LR', 'R')
except TypeError as error:
    print(str(error))
try:
    search()
except TypeError as error:
    print(str(error))
try:
    search('LR', sub='R')
except TypeError as error:
    print(str(error))
try:
    'LR'.index('X')
except ValueError as error:
    print(str(error))
''',
    }

    def test_bound_receiver_is_retained(self):
        self.check('captured')

    def test_descriptors_as_callable_values(self):
        self.check('descriptor')

    def test_unicode_uses_the_same_predicates(self):
        self.check('unicode')

    def test_bad_arguments_are_evaluated_and_raise_type_error(self):
        self.check('invalid')

    def test_bound_search_and_descriptor_share_the_direct_kernel(self):
        self.check('captured_search')

    def test_descriptor_receiver_check_and_search_error_order(self):
        self.check('invalid_search')
