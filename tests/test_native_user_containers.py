"""Typed user containers retain their own backing values and class identity."""
import shutil
import unittest

import test_native_stdio as stdio_tests

from py2fastrust import transpile


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class UserContainerTests(unittest.TestCase):
    setUpClass = classmethod(stdio_tests.NativeStdioTests.setUpClass.__func__)
    tearDownClass = classmethod(stdio_tests.NativeStdioTests.tearDownClass.__func__)
    compile = stdio_tests.NativeStdioTests.compile
    differential = stdio_tests.NativeStdioTests.differential

    def test_dictionary_and_list_backing_copies(self):
        self.differential("""from collections import UserDict, UserList
print(UserDict({1: 2})[1], UserList([7])[0])
source = {'a': [2]}
d = UserDict(source)
d['b'] = [4]
d.data['a'].append(3)
copied = UserDict(d)
copied['a'] = [8]
print(source, d, copied, repr(d), len(d), bool(d))
print(d.get('b'), d.get('missing'), d.get('missing', [9]))
print(isinstance(d, UserDict), isinstance(d, dict))
d.clear()
print(source, d, bool(d))
original = [7, 8]
wrapped = UserList(initlist=original)
wrapped[-1] = 3
wrapped.append(9)
wrapped.insert(0, 2)
wrapped.reverse()
copy = UserList(wrapped)
wrapped.data.append(5)
print(original, wrapped, copy, wrapped.pop(), wrapped[0], len(wrapped), bool(wrapped))
print(wrapped.data, isinstance(wrapped, UserList), isinstance(wrapped, list))
""", profiles=(False, True))

    def test_user_string_repr_conversion_and_index_wrapper(self):
        self.differential("""from collections import UserString as Text
print(str(Text('route')))
value = Text(seq=input())
character = value[-1]
print(value, repr(value), value.data, len(value), bool(value))
print(character, repr(character), character.data, isinstance(character, Text), isinstance(character, str))
print(str(Text(39)), str(Text(value)), not Text(''))
""", inputs=(b'route\n', 'ルート\n'.encode()), profiles=(False, True), string_mode='unicode')


class UserContainerBoundaryTests(unittest.TestCase):
    def test_rebinding_and_string_slicing_need_separate_protocols(self):
        for source in (
            'from collections import UserList\nx = UserList([1]); x.data = [2]',
            'from collections import UserString\nprint(UserString("route")[:1])',
        ):
            with self.subTest(source=source):
                result = transpile(source)
                self.assertFalse(result.success)
                self.assertEqual(result.diagnostics[0].code, 'E006')
