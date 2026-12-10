"""Compact output keeps behaviour while shortening names, strings and layout."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile
from py2fastrust.rust_compact import compact


PROGRAMS = [
    # Classes, closures, recursion and labelled loops on the framed path.
    ('class Node:\n'
     '    def __init__(self, value):\n        self.value = value\n        self.next = None\n'
     'def build(n):\n    head = None\n    for i in range(n):\n        node = Node(i)\n        node.next = head\n        head = node\n    return head\n'
     'def total(node):\n    return 0 if node is None else node.value + total(node.next)\n'
     'def counter():\n    seen = []\n    def add(x):\n        seen.append(x)\n        return len(seen)\n    return add\n'
     'n = int(input())\nadd = counter()\nprint(total(build(n)), add(3), add(4))\n'
     'for i in range(3):\n    for j in range(3):\n        if i * j == 2:\n            break\n    else:\n        continue\n    print("break", i, j)\n', '6\n'),
    # Text with braces, quotes and escapes; formatting and dictionaries.
    ('words = input().split()\nd = {}\nfor w in words:\n    d[w] = d.get(w, 0) + 1\n'
     'print("{" + "}", \'"\', "\\\\", "\\t|", f"{len(words)}:{{x}}")\n'
     'print(sorted(d.items()), repr("it\'s"), ord("\'"), chr(34))\n'
     'print("%d-%s" % (3, "b"), "{} {}".format(1, "{}"))\n', 'b a b c\n'),
    # Handlers match a raised error by class; the bound message is observed.
    ('try:\n    int("x")\nexcept ValueError as error:\n    print("caught", error)\n'
     'try:\n    [][1]\nexcept IndexError:\n    print("index")\n'
     'print("ValueError: invalid literal for int() with base 10: \'x\'")\n', ''),
    # A starred print of a generator: the removed callee binding leaves no lone inner block.
    ('def solve():\n    values = [int(x) for x in input().split()]\n    print(*(value + 1 for value in values))\n'
     '    print(*values, sep="-")\nsolve()\n', '1 2\n'),
    # Deleting deque items: the removed value is released without dropping a Copy value.
    ('from collections import deque\ndef delete(d):\n    del d[0]\nd = deque(range(int(input())))\ndelete(d)\nprint(d[0])\n'
     'e = deque(["a", "b"])\ndel e[-1]\nprint(e)\n', '3\n'),
    # sys.stdin reads used directly as conversion arguments need no extra braces.
    ('import sys\nprint(int(sys.stdin.readline()))\nprint(sys.stdin.readline().strip(), len(sys.stdin.read(3)))\n', '3\nab\nxyzw\n'),
    # Platform libm functions are declared in an edition 2024 extern block.
    ('import math\nx = float(input())\nprint(math.erf(x), math.asinh(x), math.atanh(x / 2), math.exp(x))\n', '0.5\n'),
    # A tail block left with one expression after an unused let goes is unwrapped.
    ('from math import gcd, lcm\nvalues = list(map(int, input().split()))\nprint(gcd(*values), lcm(*values))\n', '6 9\n'),
]


def _run(rust, data, folder, name):
    path = Path(folder) / f'{name}.rs'
    path.write_text(rust)
    binary = Path(folder) / name
    built = subprocess.run(['rustc', '--edition=2024', '-O', str(path), '-o', str(binary)],
                           capture_output=True, text=True, timeout=300)
    return built, (subprocess.run([str(binary)], input=data, capture_output=True, text=True, timeout=60)
                   if built.returncode == 0 else None)


class RustCompactTests(unittest.TestCase):
    def test_layout_keeps_header_and_line_breaks(self):
        source = 'x = int(input())\nif x > 0:\n    print(x)\n'
        plain = transpile(source, TranspileOptions(compact=False)).rust_source
        short = transpile(source, TranspileOptions(compact=True)).rust_source
        header = plain[:plain.index('\n#![')]
        self.assertTrue(short.startswith(header))
        body = short[len(header):]
        self.assertFalse(any(line[:1] in (' ', '\t') for line in body.splitlines()))
        self.assertNotIn('//', ''.join(line for line in body.splitlines() if line.lstrip().startswith('//')))
        self.assertLess(len(short), len(plain))

    def test_unknown_text_is_returned_unchanged(self):
        for text in ('fn main(){let s="open;}\n', 'fn main(){/* open\n}\n', 'fn main(){let c=\'\\x;}\n'):
            self.assertEqual(compact(text), text)

    def test_owned_names_keep_their_naming_style(self):
        text = ('struct NativeBox{native_value:i64}\nconst NATIVE_LIMIT:i64=3;\n'
                'fn native_get(native_box:&NativeBox)->i64{native_box.native_value+NATIVE_LIMIT}\n'
                'fn main(){let native_box=NativeBox{native_value:4};println!("{}",native_get(&native_box));}\n')
        short = compact(text)
        self.assertNotIn('native', short.lower())
        self.assertIn('struct ', short)
        name = short.split('struct ')[1].split('{')[0]
        self.assertTrue(name[0].isupper() and not name.isupper() or len(name) == 1)
        constant = short.split('const ')[1].split(':')[0]
        self.assertEqual(constant, constant.upper())

    def test_unused_declarations_and_trait_imports_are_removed(self):
        text = ('fn first(){use std::fmt::Write as _;let mut native_unused:Option<i64>=None;let native_kept=3;'
                'let native_empty=NativeUnit{};let mut native_store:Option<i64>=None;native_store=Some(native_effect());'
                'println!("{}",native_kept);}\n'
                'fn second(){use std::fmt::Write as _;let mut native_text=String::new();write!(native_text,"x").unwrap();'
                'let native_inline=4;println!("{native_inline}");let native_read=None::<i64>;let native_alias=native_read;'
                'println!("{:?}",native_alias);}\n'
                'struct NativeUnit{}\nfn native_effect()->i64{1}\nfn main(){first();second();}\n')
        short = compact(text)
        first = short.split('fn ', 2)[1]
        self.assertNotIn('Write', first)
        self.assertNotIn('None;', first)
        self.assertEqual(first.count('let _='), 1, first)
        second = short.split('fn ', 2)[2]
        self.assertIn('Write as _', second)
        self.assertIn('native_inline', second)
        self.assertEqual(short.count('\n'), text.count('\n'))

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_removed_declarations_keep_behaviour(self):
        text = ('use std::io::Write as _;\nfn effect(log:&mut Vec<i64>)->i64{log.push(7);1}\n'
                'fn main(){let mut log=Vec::new();let mut stored:Option<i64>=None;stored=Some(effect(&mut log));'
                'let unused=5;let mut out=String::new();{use std::fmt::Write as _;write!(out,"{:?}",log).unwrap();}'
                'std::io::stdout().write_all(out.as_bytes()).unwrap();}\n')
        with tempfile.TemporaryDirectory(prefix='pytors-compact-unused-') as folder:
            for name, source in (('plain', text), ('short', compact(text))):
                path = Path(folder) / f'{name}.rs'
                path.write_text(source)
                built = subprocess.run(['rustc', '--edition=2021', str(path), '-o', str(path.with_suffix(''))],
                                       capture_output=True, text=True, timeout=120)
                self.assertEqual(built.returncode, 0, built.stderr)
                run = subprocess.run([str(path.with_suffix(''))], capture_output=True, text=True, timeout=30)
                self.assertEqual(run.stdout, '[7]')

    def test_inline_format_arguments_are_not_renamed(self):
        text = 'fn main(){let native_count=3;let native_other=native_count+1;println!("{native_count} {}",native_other);}\n'
        short = compact(text)
        self.assertIn('let native_count=', short)
        self.assertNotIn('native_other', short)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_programs_behave_the_same_and_build_without_warnings(self):
        with tempfile.TemporaryDirectory(prefix='pytors-compact-') as folder:
            for index, (source, data) in enumerate(PROGRAMS):
                with self.subTest(index=index):
                    expected = subprocess.run([sys.executable, '-c', source], input=data, capture_output=True, text=True, timeout=60)
                    for flag in (False, True):
                        result = transpile(source, TranspileOptions(compact=flag))
                        self.assertTrue(result.success, result.diagnostics)
                        built, actual = _run(result.rust_source, data, folder, f'p{index}_{int(flag)}')
                        self.assertEqual(built.returncode, 0, built.stderr)
                        self.assertNotIn('warning', built.stderr)
                        self.assertEqual((actual.returncode, actual.stdout), (expected.returncode, expected.stdout))

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_nested_tuple_ordering_builds_without_warnings(self):
        source = 'score = float("nan")\nprint(((score, 0), 0) < ((score, 1), 1))\n'
        expected = subprocess.check_output([sys.executable, '-c', source], text=True)
        with tempfile.TemporaryDirectory(prefix='pytors-tuple-braces-') as folder:
            for flag in (False, True):
                with self.subTest(compact=flag):
                    result = transpile(source, TranspileOptions(compact=flag))
                    self.assertTrue(result.success, result.diagnostics)
                    built, actual = _run(result.rust_source, '', folder, f'tuple_{int(flag)}')
                    self.assertEqual(built.returncode, 0, built.stderr)
                    self.assertEqual(built.stderr, '')
                    self.assertEqual(actual.returncode, 0, actual.stderr)
                    self.assertEqual(actual.stdout, expected)

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_discarded_text_read_builds_without_warnings(self):
        source = 'import sys\ntry:\n    sys.stdin.readline()\nexcept ValueError:\n    pass\n'
        cases = ((source, ''), (source + 'print(sys.stdin.readline().strip())\n', 'header\nkept\n'))
        with tempfile.TemporaryDirectory(prefix='pytors-discarded-read-') as folder:
            for index, (program, stdin) in enumerate(cases):
                expected = subprocess.run([sys.executable, '-c', program], input=stdin, capture_output=True, text=True, timeout=60)
                for flag in (False, True):
                    with self.subTest(index=index, compact=flag):
                        result = transpile(program, TranspileOptions(compact=flag))
                        self.assertTrue(result.success, result.diagnostics)
                        built, actual = _run(result.rust_source, stdin, folder, f'discard_{index}_{int(flag)}')
                        self.assertEqual(built.returncode, 0, built.stderr)
                        self.assertEqual(built.stderr, '')
                        self.assertEqual((actual.returncode, actual.stdout, actual.stderr),
                                         (expected.returncode, expected.stdout, expected.stderr))

    @unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
    def test_uncaught_errors_keep_their_class_when_messages_are_unobserved(self):
        source = 'n = int(input())\nprint(n)\nprint([1, 2][n])\n'
        with tempfile.TemporaryDirectory(prefix='pytors-compact-error-') as folder:
            result = transpile(source, TranspileOptions(compact=True))
            self.assertTrue(result.success, result.diagnostics)
            built, actual = _run(result.rust_source, '5\n', folder, 'error')
            self.assertEqual(built.returncode, 0, built.stderr)
            self.assertEqual((actual.returncode, actual.stdout), (1, '5\n'))
            self.assertEqual(actual.stderr.strip().splitlines()[-1].split(':')[0], 'IndexError')

    def test_bound_exceptions_keep_full_messages(self):
        source = 'try:\n    print([1][int(input())])\nexcept IndexError as error:\n    print(error)\n'
        plain = transpile(source, TranspileOptions(compact=False)).rust_source
        short = transpile(source, TranspileOptions(compact=True)).rust_source
        self.assertIn('IndexError: list index out of range', plain)
        self.assertIn('IndexError: list index out of range', short)
        unbound = transpile(source.replace(' as error', '').replace('print(error)', 'print(0)'), TranspileOptions(compact=True)).rust_source
        self.assertNotIn('IndexError: list index out of range', unbound)

    def test_cli_compacts_by_default(self):
        with tempfile.TemporaryDirectory(prefix='pytors-compact-cli-') as folder:
            entry = Path(folder) / 'main.py'
            entry.write_text('def native_like(value):\n    return value + 1\nprint(native_like(int(input())))\n')
            outputs = {}
            for flags in ((), ('--no-compact',)):
                output = Path(folder) / f'main{len(flags)}.rs'
                cli = subprocess.run([sys.executable, '-m', 'py2fastrust', str(entry), '-o', str(output), *flags],
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual(cli.returncode, 0, cli.stderr)
                outputs[flags] = output.read_text()
            self.assertLess(len(outputs[()]), len(outputs[('--no-compact',)]))


if __name__ == '__main__':
    unittest.main()
