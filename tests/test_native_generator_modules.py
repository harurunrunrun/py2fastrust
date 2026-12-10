"""Source generators retain live typed references to linked modules."""
import shutil
import unittest

import test_native_module_linking as linked_modules


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class SourceGeneratorModuleTests(unittest.TestCase):
    exercise = linked_modules.NativeLinkedModuleTests.exercise

    def test_initialized_module_as_generator_parameter(self):
        self.exercise({
            'main.py': '''import policy

def choose(config):
    yield config.scale

print(next(choose(policy)))
''',
            'policy.py': 'scale = 7\n',
        })

    def test_alias_keeps_actual_module_and_observes_later_writes(self):
        self.exercise({
            'main.py': '''import policy
import other

def choose(config):
    alias = config
    for _ in iter(range(2)):
        yield alias.scale

saved = policy
stream = choose(policy)
policy = other
alternate = choose(policy)
saved.scale = 9
print(next(stream), next(alternate), policy.scale)
saved.scale = 11
other.scale = 4
print(next(stream), next(alternate), saved is policy)
''',
            'policy.py': 'scale = 7\n',
            'other.py': 'scale = 2\n',
        })

    def test_lexical_capture_retains_the_actual_module_reference(self):
        self.exercise({
            'main.py': '''import package.options

def build(config):
    def read():
        yield config
    return read()

stream = build(package.options)
package.options.scale = 12
held = next(stream)
print(held is package.options, held.scale)
''',
            'package/__init__.py': '',
            'package/options.py': 'scale = 7\n',
        })
