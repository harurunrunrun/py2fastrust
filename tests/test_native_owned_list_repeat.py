"""Owned local list repetition in class methods builds the same values and
lengths as CPython for single-item, multi-item, empty and negative counts."""
import shutil
import unittest

from py2fastrust import TranspileOptions,transpile
from tests import test_native_classes as _classes


REPEAT='''class Repeater:
 def __init__(self,count):self.count=count
 def calculate(self):
  ones=[self.count]*self.count
  pairs=[self.count,-1]*self.count
  none=[5]*-self.count
  total=0
  for value in ones:total+=value
  for value in pairs:total+=value
  for value in none:total+=value
  ones[0]+=1
  return total,len(ones),len(pairs),len(none),ones[0],ones[-1],pairs[-2:]
for count in range(0,4):print(Repeater(count).calculate())
'''


class OwnedListRepeatSelection(unittest.TestCase):
    def test_repetition_uses_the_owned_runtime(self):
        for mode in ('i64','i128','bigint'):
            with self.subTest(mode=mode):
                result=transpile(REPEAT,TranspileOptions(integer=mode,license='none'))
                self.assertTrue(result.success,result.diagnostics)
                self.assertIn('class_owned_list_repeat(',result.rust_source)


@unittest.skipUnless(shutil.which('rustc'),'rustc is required')
class OwnedListRepeatExecution(unittest.TestCase):
    compile=_classes.NativeClassTests.compile
    compare=_classes.NativeClassTests.compare

    def test_repetition_matches_cpython(self):self.compare(REPEAT)


if __name__=='__main__':
    unittest.main()
