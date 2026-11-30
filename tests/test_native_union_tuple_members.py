"""Tuple values enter the union member that accepts every field, whatever the member order."""
import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SOURCE = '''class Node:
 def __init__(self,n):self.payload=(n,n+1);self.link=None
node=Node(3)
node.link=node
for payload in [(7,8),None,9,('text',2)]:
 node.payload=payload
 print(node.payload,node.link is node)
'''

CHECK = '''import sys
sys.path.insert(0, sys.argv[1])
from py2fastrust import transpile, TranspileOptions
result = transpile(sys.argv[2], TranspileOptions(integer="i64"))
print(result.success, "" if result.success else result.diagnostics[0].message[:120])
'''


class NativeUnionTupleMemberTests(unittest.TestCase):
    def test_hash_seed_does_not_change_the_chosen_member(self):
        # Seed 19 once ordered a merged (int|str, int) member after (int, int),
        # and ('text', 2) was then coerced into the narrower tuple.
        for seed in ('0', '19', '23'):
            with self.subTest(seed=seed):
                done = subprocess.run([sys.executable, '-c', CHECK, str(ROOT), SOURCE], text=True,
                                      capture_output=True, timeout=300,
                                      env={**os.environ, 'PYTHONHASHSEED': seed})
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout.split()[0], 'True', done.stdout)


if __name__ == '__main__':
    unittest.main()
