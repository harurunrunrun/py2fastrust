"""raise SystemExit[(code)] terminates like sys.exit(code) (#602)."""
import unittest

from test_native_exception_handlers import compare


CASES = {
    'helper': 'def stop():\n    print("done")\n    raise SystemExit\nstop()\nprint("unreachable")\n',
    'status': 'def stop(c):\n    raise SystemExit(c)\nprint("x")\nstop(3)\n',
    'message': 'print("a")\nraise SystemExit("bye")\n',
    'zero': 'for i in range(3):\n    print(i)\n    if i == 1:\n        raise SystemExit(0)\n',
}


class RaiseSystemExitTests(unittest.TestCase):
    def test_raise_system_exit(self):
        for name, source in CASES.items():
            with self.subTest(name=name):
                compare(self, source, '', integers=('i64', 'bigint'))


if __name__ == '__main__':unittest.main()
