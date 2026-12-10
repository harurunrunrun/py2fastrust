"""A source generator retains a live builtin-list cursor across delegation."""

import unittest

from test_native_exception_handlers import compare


ORIGINAL = '''def moves():
    yield from [4, 7]

print(list(moves()))
'''


LIVE = '''def chosen(values):
    print("start delegation")
    return values

def move(values):
    yield -1
    yield from chosen(values)
    yield 99

values = [4, 7, 8]
alias = values
cursor = move(values)
print("created", next(cursor))
print(next(cursor))
values = [100]
alias[1] = 10
alias.pop()
alias.append(20)
print(next(cursor))
alias.append(30)
print(list(cursor))
alias.append(40)
print(list(cursor), values)
'''


CONTROL = '''def walk(enabled):
    for i in range(3):
        if not enabled:
            yield from []
            continue
        yield from [i, str(i)]
        if i == 1:
            break
        yield 30
    else:
        yield 40
    yield from [50]
    yield 60

print(list(walk(False)))
print(list(walk(True)))
'''


EXHAUSTION = '''def walk(values):
    yield from values
    yield 9

values = [1, 2]
cursor = walk(values)
print(next(cursor))
values.pop()
print(next(cursor))
values.append(3)
print(list(cursor))
'''


class NativeYieldFromListTests(unittest.TestCase):
    def test_reported_builtin_list(self):
        compare(self, ORIGINAL, '', integers=('i64', 'bigint'))

    def test_evaluation_and_list_mutation_across_suspension(self):
        compare(self, LIVE, '', integers=('i64', 'bigint'))

    def test_empty_and_nested_delegation_preserve_control_flow(self):
        compare(self, CONTROL, '', integers=('i64', 'bigint'))

    def test_exhausted_delegate_is_released(self):
        compare(self, EXHAUSTION, '', integers=('i64', 'bigint'))

    def test_send_none_and_close_share_the_live_delegate(self):
        compare(self, '''def walk(items):
    yield from items
    print("unreachable")

items = [1, 2]
cursor = walk(items)
print(cursor.send(None))
items[1] = 7
print(cursor.send(None))
print(cursor.close(), list(cursor))
''', '', integers=('i64', 'bigint'))

    def test_throw_origin_is_the_delegation_line(self):
        compare(self, '''def walk(items):
    yield from items
    print("unreachable")

cursor = walk([1, 2])
print(next(cursor))
cursor.throw(ValueError("stop"))
''', '', integers=('i64', 'bigint'))
