"""Dictionary unpacking merges original typed mapping operands in source order."""
import unittest

from py2fastrust import transpile
from test_native_exception_handlers import compare


class DictionaryDisplayTests(unittest.TestCase):
    def test_overwrite_preserves_first_key_and_shared_values(self):
        compare(self, '''initial = {0: [1]}
def last():
    print("last")
    initial[0].append(4)
    return {1: [5]}
def explicit():
    print("explicit")
    return [6]
result = {False: [9], **initial, 2: explicit(), **last(), True: [7]}
print(result, initial, list(result))
''', '')

    def test_long_explicit_chunk_between_mapping_operands(self):
        entries=', '.join(f'{index}: {index+2}' for index in range(17))
        compare(self, f'''left = {{1: 8, -1: 9}}
right = {{3: 6, 19: 4}}
result = {{**left, {entries}, **right, 21: 5, 22: 6}}
cursor = iter(result)
print(next(cursor))
del result[-1]
result[20] = 8
print(list(cursor), result[1], result[3])
''', '')

    def test_nonmapping_unpack_is_positioned(self):
        result=transpile('print({**[(1,2)]})\n')
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].code,'E006')
        self.assertIn('dictionary ** expansion',result.diagnostics[0].message)
