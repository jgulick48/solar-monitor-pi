"""The collector's station reader (collector.station_loop): an Ecowitt gateway every 10 seconds, the others every
minute, and a station that stops answering logged once.
Run: python3 -m unittest discover -s tests -v"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
import collector  # noqa: E402


class StationLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.stack = self.tmp.name
        os.makedirs(os.path.join(self.stack, "state"))

    def weather(self, doc):
        with open(os.path.join(self.stack, "state", "weather.json"), "w") as f:
            json.dump(doc, f)

    def run_loop(self, reads, sample):
        """Run the loop for `reads` reads; returns (the waits asked for, what was logged)."""
        waits, logged = [], []
        with mock.patch.object(collector, "station_sample", sample), \
                mock.patch.object(collector, "log", lambda *a: logged.append(" ".join(str(x) for x in a))):
            collector.station_loop(self.stack, stop=lambda: len(waits) >= reads, wait=waits.append)
        return waits, logged

    def test_how_often(self):
        self.assertEqual(collector.station_every(self.stack), 60)                     # nothing set up
        self.weather({"source": "station", "station": {"type": "ecowitt", "host": "192.0.2.5"}})
        self.assertEqual(collector.station_every(self.stack), 10)
        for kind in ("tempest", "weatherlink"):
            self.weather({"source": "station", "station": {"type": kind, "host": "192.0.2.5"}})
            self.assertEqual(collector.station_every(self.stack), 60)
        self.weather({"source": "push", "station": {"type": "ecowitt", "host": "192.0.2.5"}})   # it sends its data itself
        self.assertEqual(collector.station_every(self.stack), 60)

    def test_ecowitt_is_read_every_ten_seconds(self):
        self.weather({"source": "station", "station": {"type": "ecowitt", "host": "192.0.2.5"}})
        calls = []
        waits, logged = self.run_loop(3, calls.append)
        self.assertEqual(calls, [self.stack] * 3)
        self.assertEqual(logged, [])
        for w in waits:
            self.assertGreater(w, 9.0)
            self.assertLessEqual(w, 10.0)

    def test_a_slow_read_shortens_the_wait(self):
        self.weather({"source": "station", "station": {"type": "ecowitt", "host": "192.0.2.5"}})
        clock = iter([100.0, 104.0, 200.0, 230.0])            # a read of 4 s, then one of 30 s
        with mock.patch.object(collector.time, "time", lambda: next(clock)):
            waits, _ = self.run_loop(2, lambda stack: None)
        self.assertEqual(waits, [6.0, 1.0])

    def test_a_dead_station_is_logged_once(self):
        self.weather({"source": "station", "station": {"type": "ecowitt", "host": "192.0.2.5"}})
        answers = iter([OSError("timed out"), OSError("timed out"), OSError("timed out"), None, None, OSError("refused")])

        def sample(stack):
            a = next(answers)
            if a:
                raise a

        waits, logged = self.run_loop(6, sample)
        self.assertEqual(len(waits), 6)                         # it keeps reading
        self.assertEqual(logged, ["station read failed: timed out", "station answers again", "station read failed: refused"])


if __name__ == "__main__":
    unittest.main()
