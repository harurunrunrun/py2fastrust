"""time module clocks and sleep, compared with CPython on clock-independent output."""
import unittest

from py2fastrust import TranspileOptions, transpile
from test_native_exception_handlers import compare


class NativeTimeModuleTests(unittest.TestCase):
    def test_clock_information_uses_clock_identity_and_checks_names(self):
        compare(self, 'from time import get_clock_info as info\n'
                'for name in ("time", "monotonic", "perf_counter", "process_time", "thread_time"):\n'
                '    clock = info(name)\n'
                '    print(clock.monotonic, clock.adjustable)\n'
                'for name in ("bad", "\\0", 7):\n'
                '    try:\n'
                '        print(info(name).monotonic)\n'
                '    except ValueError as e:\n'
                '        print("ValueError", e)\n'
                '    except TypeError as e:\n'
                '        print("TypeError", e)\n', '')

    def test_gmtime_uses_utc_calendar_and_floors_fractional_seconds(self):
        compare(self, 'import time\nfrom time import gmtime as utc\n'
                'for timestamp in (-2203891200, -86400, -1, 0, 86400, 951782400, 1709164800, 4107542400):\n'
                '    stamp = utc(timestamp)\n'
                '    print(stamp.tm_year, stamp.tm_mon, stamp.tm_mday, stamp.tm_wday, stamp.tm_yday)\n'
                'for timestamp in (-86400.01, -1.01, -0.01, 0.01, 60.99):\n'
                '    stamp = utc(timestamp)\n'
                '    print(stamp.tm_hour, stamp.tm_min, stamp.tm_sec, stamp.tm_isdst, stamp.tm_zone, stamp.tm_gmtoff)\n'
                'print(utc(True).tm_sec, abs(time.gmtime().tm_year - utc(None).tm_year) <= 1)\n', '')

    def test_gmtime_timestamp_and_arity_errors(self):
        compare(self, 'import time\n'
                'for call in [lambda: time.gmtime(1e100), lambda: time.gmtime(float("nan")),\n'
                '             lambda: time.gmtime("1"), lambda: time.gmtime(0, 1),\n'
                '             lambda: time.gmtime(seconds=0), lambda: time.gmtime(72057594037927936)]:\n'
                '    try:\n'
                '        call()\n'
                '    except OverflowError as e:\n'
                '        print("OverflowError", e)\n'
                '    except ValueError as e:\n'
                '        print("ValueError", e)\n'
                '    except TypeError as e:\n'
                '        print("TypeError", e)\n'
                '    except OSError as e:\n'
                '        print("OSError", e)\n', '')

    def test_clocks_measure_elapsed_work(self):
        compare(self, 'import time\nstart = time.time()\ntotal = 0\nfor i in range(200000):\n    total += i * i\nend = time.time()\n'
                'print(total, end >= start, type(end).__name__, end > 1.6e9)\n'
                'from time import perf_counter, monotonic, perf_counter_ns, monotonic_ns, time_ns\n'
                'a, b = perf_counter(), monotonic()\nc, d = perf_counter_ns(), monotonic_ns()\n'
                'print(perf_counter() >= a, monotonic() >= b, perf_counter_ns() >= c, monotonic_ns() >= d, type(c).__name__)\n'
                'print(time_ns() // 10**9 >= int(start) - 1)\n', '')

    def test_sleep_waits_and_converts_durations(self):
        compare(self, 'import time\nbefore = time.perf_counter()\ntime.sleep(0.02)\ntime.sleep(0)\ntime.sleep(False)\nprint(time.perf_counter() - before >= 0.02)\n'
                'for value in [-1, -0.5, float("nan"), 10**30, 1e300, "x", None]:\n    try:\n        time.sleep(value)\n    except ValueError as error:\n        print("ValueError", error)\n'
                '    except OverflowError as error:\n        print("OverflowError", error)\n    except TypeError as error:\n        print("TypeError", error)\n', '')

    def test_binding_errors_and_uncaught_sleep_error(self):
        compare(self, 'import time\nfor call in [lambda: time.time(1), lambda: time.sleep(), lambda: time.monotonic_ns(2)]:\n    try:\n        call()\n'
                '    except TypeError as error:\n        print(error)\nn = int(input())\ntime.sleep(n)\nprint("unreachable")\n', '-3\n')

    def test_source_instance_duration_is_positioned(self):
        result = transpile('import time\nclass D:\n    pass\ntime.sleep(D())\n', TranspileOptions(filename='tm.py'))
        self.assertFalse(result.success)
        self.assertIn('tm.py:4:', '\n'.join(map(str, result.diagnostics)))

    def test_overflow_messages_follow_the_converting_cpython_release(self):
        # Python/pytime.c changed both texts in 3.14.7.
        from py2fastrust.native_time_module import overflow_messages
        self.assertEqual(overflow_messages((3, 14, 6)),
                         ('timestamp too large to convert to C PyTime_t', 'timestamp out of range for platform time_t'))
        self.assertEqual(overflow_messages((3, 14, 7)), ('timestamp out of range for C PyTime_t',) * 2)


if __name__ == '__main__':
    unittest.main()
