"""Plain instance reconstruction preserves identity, fields and memo aliases."""
from textwrap import dedent
import unittest

from test_native_exception_handlers import compare


class NativeDefaultInstanceCopyTests(unittest.TestCase):
    def test_shallow_copy_allocates_without_calling_init(self):
        compare(self, dedent("""\
            from copy import copy

            class Bid:
                def __init__(self):
                    print('init')
                    self.score = [1]

            a = Bid()
            b = copy(a)
            b.score.append(2)
            print(a.score, a is b, a.score is b.score)
            b.score = [7]
            print(a.score, b.score)
        """), '')

    def test_deep_copy_memo_preserves_shared_typed_fields(self):
        compare(self, dedent("""\
            from copy import deepcopy

            class Bid:
                def __init__(self):
                    self.score = [1]
                    self.same = self.score

            a = Bid()
            b = deepcopy(a)
            b.score.append(2)
            print(a.score, b.score, a.score is b.score)
            print(a is b, b.same is b.score, b.same)
        """), '')

    def test_inherited_fields_and_missing_attributes(self):
        compare(self, dedent("""\
            from copy import copy, deepcopy

            class Root:
                def __init__(self, add):
                    self.score = [4]
                    if add:
                        self.extra = [8]

            class Bid(Root):
                pass

            source = Bid(bool(int(input())))
            for clone in [copy(source), deepcopy(source)]:
                print(type(clone) is Bid, clone.score is source.score)
                try:
                    print(clone.extra)
                except AttributeError:
                    print('missing')
        """), '0\n')

    def test_empty_instance_deepcopy_has_its_own_identity(self):
        compare(self, 'from copy import deepcopy\nclass Box: pass\na=Box()\nprint(deepcopy(a) is a)\n', '')
