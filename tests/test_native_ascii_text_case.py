"""Builtin case conversion, overriding methods, and eager error arguments."""
import shutil
import unittest

from py2fastrust import transpile,TranspileOptions
from tests import test_native_classes as _classes


@unittest.skipUnless(shutil.which('rustc'),'rustc is required')
def _unicode_run(case, source, stdin=''):
    import subprocess, sys, tempfile, shutil
    from pathlib import Path
    expected = subprocess.run([sys.executable, '-c', source], input=stdin, capture_output=True, text=True, timeout=60).stdout
    result = transpile(source, TranspileOptions(string_mode='unicode'))
    case.assertTrue(result.success, result.diagnostics)
    directory = Path(tempfile.mkdtemp())
    try:
        (directory / 'main.rs').write_text(result.rust_source)
        built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory, capture_output=True, text=True, timeout=600)
        case.assertEqual(built.returncode, 0, built.stderr[-2000:])
        actual = subprocess.run([str(directory / 'main')], input=stdin, capture_output=True, text=True, timeout=60).stdout
    finally:
        shutil.rmtree(directory)
    case.assertEqual(actual, expected)


class AsciiTextCaseTests(unittest.TestCase):
    compile=_classes.NativeClassTests.compile
    compare=_classes.NativeClassTests.compare

    def test_ascii_strings_without_class_definitions(self):
        self.compare("s='Abc Z9!';print(s.upper(),s.lower(),s)\n")

    def test_finite_str_bytes_alternatives(self):
        self.compare("def show(flag):\n value='aB' if flag else b'cD'\n print(value.upper(),value.lower())\nshow(True)\nshow(False)\n")

    def test_non_ascii_bytes_are_not_case_mapped(self):
        self.compare("print(b'AbC \\xff'.upper(),b'AbC \\xff'.lower())\n")

    def test_receiver_and_argument_effects_precede_type_error(self):
        self.compare("def owner():\n print('owner')\n return 'Cat'\ndef argument():\n print('argument')\n return 1\nprint(owner().upper(argument()))\n")

    def test_same_named_class_method_keeps_normal_dispatch(self):
        self.compare("class Text:\n def upper(self, value):return value+19\nprint(Text().upper(2))\n")

    def test_unicode_mode_uses_full_case_mappings(self):
        _unicode_run(self,"print('Straße'.upper())\n")


if __name__=='__main__':unittest.main()
