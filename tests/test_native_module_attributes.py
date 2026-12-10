"""Ordinary source-module deletion and attribute presence across aliases."""
import shutil
import unittest

import test_native_module_linking as linked


@unittest.skipUnless(shutil.which('rustc'),'rustc is required')
class ModuleAttributeTests(unittest.TestCase):
    exercise=linked.NativeLinkedModuleTests.exercise

    def test_deletion_through_alias_and_reassignment(self):
        self.exercise({
            'metric.py': 'score = None\n',
            'main.py': '''import metric
from metric import score as saved
alias = metric
def owner():
    print("visit")
    return alias
print(hasattr(metric, "score"))
del owner().score
print(hasattr(metric, "score"), saved)
metric.score = 8
print(hasattr(alias, "score"), alias.score)
''',
        })

    def test_missing_member_stops_multi_target_deletion(self):
        self.exercise({
            'metric.py': 'score = 4\n',
            'main.py': '''import metric
print(hasattr(metric, "missing"))
try:
    del metric.missing, metric.score
except AttributeError as error:
    print(error)
print(hasattr(metric, "score"), metric.score)
del metric.score
del metric.score
''',
        })

    def test_reported_module_attribute_removal(self):
        self.exercise({'metric.py': 'score = 4\n',
                       'main.py': 'import metric\ndel metric.score\nprint(hasattr(metric, "score"))\n'})
