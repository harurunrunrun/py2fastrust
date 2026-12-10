"""@dataclass classes: generated __init__, __eq__ and __repr__, unhashable instances."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from py2fastrust import TranspileOptions, transpile


FIELDS = '''from dataclasses import dataclass, field

@dataclass
class P:
    x: int
    y: int = 0
    tags: list = field(default_factory=list)
    label: str = field(default="p")

    def dist(self, o):
        return abs(self.x - o.x) + abs(self.y - o.y)

ORIGIN = P(0)

def main():
    a = P(1, 2)
    b = P(4, y=6)
    c = P(3)
    a.tags.append("q")
    c.y += 5
    print(a.dist(b), c.y, a.tags, c.tags, a.x, P.y, P.label, ORIGIN.dist(a))
    print(a == P(1, 2, ["q"]), a == b, a != c, a == 3, 3 != a, a is a, c.tags is P(3).tags)
    print(a, [b, c], str(ORIGIN), f"{c!r}")
    items = [P(2), P(3), P(2)]
    print(items.index(P(3)), items.count(P(2)), P(3) in items, P(9) not in items)
    items.remove(P(2))
    print(items)
    try:
        P()
    except TypeError as e:
        print("TypeError", e)
    try:
        P(1, 2, [], "x", 5)
    except TypeError as e:
        print("TypeError", e)
main()
'''

NESTED = '''from dataclasses import dataclass

@dataclass
class Point:
    x: int
    y: int

@dataclass
class Order:
    idx: int
    src: Point
    dst: Point

@dataclass
class Stop:
    order: Order
    is_dst: bool

    @property
    def pt(self):
        return self.order.dst if self.is_dst else self.order.src

def main():
    o = Order(1, Point(1, 2), Point(5, 7))
    stops = [Stop(o, False), Stop(o, True)]
    total = 0
    prev = Point(0, 0)
    for s in stops:
        p = s.pt
        total += abs(prev.x - p.x) + abs(prev.y - p.y)
        prev = p
    print(total, stops[1], stops[0].pt == Point(1, 2), stops[0] == Stop(o, False))
main()
'''

FROZEN = '''from dataclasses import dataclass


@dataclass(frozen=True)
class Project:
    duration: int
    due: int
    reward: int = 0


@dataclass(eq=True, frozen=False, repr=True)
class Slot:
    start: int


p = Project(2, 4, 7)
print(p.reward, p, p == Project(2, 4, 7), Project(1, 1))
s = Slot(1)
s.start = 3
print(s)
'''


UNSUPPORTED = {
    'frozen_assignment': 'from dataclasses import dataclass\n@dataclass(frozen=True)\nclass P:\n    x: int\np = P(1)\np.x = 2\n',
    'non_constant_option': 'from dataclasses import dataclass\nflag = True\n@dataclass(frozen=flag)\nclass P:\n    x: int\nprint(P(1))\n',
    'options': 'from dataclasses import dataclass\n@dataclass(order=True)\nclass P:\n    x: int\nprint(P(1))\n',
    'deleted_field': 'from dataclasses import dataclass\n@dataclass\nclass P:\n    x: int\np = P(1)\ndel p.x\n',
    'container_equality': 'from dataclasses import dataclass\n@dataclass\nclass P:\n    x: int\nprint([P(1)] == [P(1)])\n',
    'self_reference': 'from dataclasses import dataclass\n@dataclass\nclass N:\n    x: int\n    nxt: list\nprint(N(1, [N(2, [])]))\n',
}


class Dataclasses(unittest.TestCase):
    def compare(self, source):
        result = transpile(source, TranspileOptions(license='none', arithmetic='python'))
        self.assertTrue(result.success, result.diagnostics)
        expected = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=60)
        directory = Path(tempfile.mkdtemp())
        try:
            (directory / 'main.rs').write_text(result.rust_source)
            built = subprocess.run(['rustc', '--edition=2021', '-O', 'main.rs', '-o', 'main'], cwd=directory,
                                   capture_output=True, text=True, timeout=600)
            self.assertEqual(built.returncode, 0, built.stderr[-3000:])
            actual = subprocess.run([str(directory / 'main')], capture_output=True, text=True, timeout=60)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)

    def test_fields_defaults_equality_and_repr(self):
        self.compare(FIELDS)

    def test_frozen_and_default_options(self):
        self.compare(FROZEN)

    def test_nested_instances_and_properties(self):
        self.compare(NESTED)

    def test_mutable_dataclass_is_unhashable_as_a_dict_key(self):
        from test_native_exception_handlers import compare
        compare(self, 'from dataclasses import dataclass\n@dataclass\nclass P:\n    x: int\n'
                      'def value():\n    print("value")\n    return 2\n'
                      'def key():\n    print("key")\n    return P(1)\n'
                      'd = {}\nd[key()] = value()\n', '')

    def test_unimplemented_layouts_are_diagnostics(self):
        for name, source in UNSUPPORTED.items():
            with self.subTest(name=name):
                result = transpile(source, TranspileOptions(license='none'))
                self.assertFalse(result.success)
                self.assertTrue(all(row.code == 'E006' and row.line > 0 for row in result.diagnostics), result.diagnostics)


if __name__ == '__main__':
    unittest.main()
