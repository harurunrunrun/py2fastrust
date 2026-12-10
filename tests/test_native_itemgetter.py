"""operator.itemgetter with integer literal items, following itemgetter_call in Modules/_operator.c."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeItemGetterTests(unittest.TestCase):
    def test_sort_and_extrema_keys(self):
        compare(self, 'from operator import itemgetter\nn = int(input())\na = [tuple(map(int, input().split())) for _ in range(n)]\n'
                'a.sort(key=itemgetter(1))\nprint(a)\nprint(max(a, key=itemgetter(0, 1)), min(a, key=itemgetter(-1)))\n'
                'print(sorted(a, key=itemgetter(1, 0), reverse=True))\nprint(list(map(itemgetter(0), a)))\n', '4\n1 5\n2 3\n9 3\n-4 5\n')

    def test_fixed_tuples_lists_and_display(self):
        compare(self, 'import operator\nrows = [(3, "c", 1.5), (1, "a", 2.5), (2, "b", 0.5)]\nby_name = operator.itemgetter(1)\n'
                'print(sorted(rows, key=by_name), sorted(rows, key=operator.itemgetter(2)))\nprint(by_name, operator.itemgetter(0, -1))\n'
                'pick = operator.itemgetter(2, 0)\nprint(pick([5, 6, 7]), pick(rows[0]), operator.itemgetter(-2)([1, 2, 3]))\n'
                'grid = [[3, 1], [1, 2], [2, 0]]\ngrid.sort(key=operator.itemgetter(1))\nprint(grid)\n', '')

    def test_index_and_binding_errors(self):
        compare(self, 'from operator import itemgetter\nget = itemgetter(3)\nfor value in [[1, 2], (1, 2)]:\n    try:\n        print(get(value))\n'
                '    except IndexError as error:\n        print("IndexError", error)\ntry:\n    get([1], [2])\nexcept TypeError as error:\n    print(error)\n'
                'try:\n    itemgetter()\nexcept TypeError as error:\n    print(error)\nprint(sorted([[1, 2], [3]], key=itemgetter(1)))\n', '')

    def test_unsupported_receiver_is_positioned(self):
        source = 'from operator import itemgetter\nd = 7\nprint(itemgetter(1)(d))\n'
        result = transpile(source, TranspileOptions(filename='ig.py'))
        self.assertFalse(result.success)
        self.assertIn('ig.py:3:', '\n'.join(map(str, result.diagnostics)))

    def test_sequence_index_size_and_left_to_right_errors(self):
        source = '''from operator import itemgetter
for row in ([10,20], (10,20), tuple(range(2))):
    try: itemgetter(9223372036854775808)(row)
    except IndexError as error: print(str(error))
    try: itemgetter(-9223372036854775809)(row)
    except IndexError as error: print(str(error))
    try: itemgetter(9223372036854775807)(row)
    except IndexError as error: print(str(error))
    try: itemgetter(3,9223372036854775808)(row)
    except IndexError as error: print(str(error))
'''
        compare(self, source, '', integers=('i128', 'bigint'))
        wide = '''from operator import itemgetter
try: itemgetter(1606938044258990275541962092341162602522202993782792835301376)([10])
except IndexError as error: print(str(error))
'''
        compare(self, wide, '', integers=('bigint',))

    def test_integer_keys_on_ranges_and_dicts(self):
        source = '''from operator import itemgetter
pick = itemgetter(-2, 0)
if int(input()):
    source = range(10, -6, -3)
else:
    source = {-2: 7, 0: 8}
print(pick(source))
row = [4]
table = {0: row}
found = itemgetter(0)(table)
found.append(5)
print(table, found is row)
try: itemgetter(5)(table)
except KeyError as error: print(str(error))
try: itemgetter(-4)(range(3))
except IndexError as error: print(str(error))
'''
        compare(self, source, '0\n')
        compare(self, source, '1\n')

    def test_full_range_index_and_large_dict_key(self):
        source = '''from operator import itemgetter
get = itemgetter(9223372036854775808)
print(get(range(9223372036854775811)))
print(get({9223372036854775808: 17}))
'''
        compare(self, source, '', integers=('i128', 'bigint'))


if __name__ == '__main__':
    unittest.main()
