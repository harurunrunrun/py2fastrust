"""random.Random instances, captured list.__getitem__ methods and frame-path
inference for nested loop targets and deletions match CPython."""
import shutil
import unittest

from tests import test_native_classes as _classes


SOURCES = {'random': 'import random\nrng = random.Random(128712)\nother = random.Random(5)\nprint(rng.randrange(10), rng.randrange(2, 8), rng.random(), rng.randint(1, 6))\nprint(rng.choice((2, 3, 4, 5, 6, 8, 10, 13)), rng.choice([7, 8, 9]), other.randrange(100))\nvalues = list(range(10))\nrng.shuffle(values)\nprint(values, rng.getrandbits(40))\nrandom.seed(1)\nprint(random.randrange(50), random.choice([1, 2, 3]), rng.randrange(1000))\nclass Holder:\n    def __init__(self, seed):\n        self.rng = random.Random(seed)\n    def roll(self, n):\n        return [self.rng.randrange(n) for _ in range(5)]\nprint(Holder(3).roll(6))\n', 'getitem': 'class Sorter:\n    def __init__(self, n):\n        self.dist = [[(i * 7 + j * 3) % 11 for j in range(n)] for i in range(n)]\n    def order(self, node, items):\n        return sorted(items, key=self.dist[node].__getitem__)\ns = Sorter(6)\nprint(s.order(2, [5, 1, 3, 0]), s.order(4, list(range(6))))\nvalues = [9, 4, 7]\nget = values.__getitem__\nvalues[0] = 1\nprint(get(0), get(-1), sorted(range(3), key=values.__getitem__))\nprint(get(5))\n', 'unpack': 'class S:\n    def length(self, route):\n        return sum(r for r in route)\n    def make(self, k):\n        return [k, k + 1]\n    def solve(self):\n        pool = []\n        for k in range(3):\n            route = self.make(k)\n            cost = self.length(route)\n            pool.append((cost, route))\n        pool.sort(key=lambda entry: entry[0])\n        pool = pool[:2]\n        for h, (cost, route) in enumerate(pool):\n            best_cost, best_route = cost, route\n            pool[h] = best_cost, best_route\n        return pool[0][1]\nr = S().solve()\nr.remove(1)\nprint(r)\n', 'choice_errors': 'import random\nrng = random.Random(9)\nprint(rng.choice([4]), random.Random().random() < 1.0)\nrng.choice([])\n', 'deferred': 'class Planner:\n    def __init__(self):\n        self.best = None\n    def build(self, k):\n        return [k, k + 1, k + 2, k + 3]\n    def trim(self, route, i):\n        block = route[i:i + 2]\n        del route[i:i + 2]\n        route[0:0] = block\n        return route\n    def run(self):\n        pool = []\n        for k in range(3):\n            route = self.build(k)\n            pool.append((sum(route), route))\n        for h, (cost, route) in enumerate(pool):\n            out = route[:]\n            out.remove(route[1])\n            pool[h] = cost, self.trim(out, 1)\n        return pool\nprint(Planner().run())\n'}


@unittest.skipUnless(shutil.which('rustc'), 'rustc is required')
class RandomInstanceExecution(unittest.TestCase):
    compile = _classes.NativeClassTests.compile
    compare = _classes.NativeClassTests.compare

    def test_programs_match_cpython(self):
        for name, source in SOURCES.items():
            with self.subTest(name=name):
                self.compare(source)


if __name__ == '__main__':
    unittest.main()
