"""Integration tests running both links through sim.run() on small scenarios."""
import unittest

from sim import run, FireAndForgetSender, AcceptAllReceiver
from workload import SCENARIOS, generate_trace
from old_link import OldSender, OldReceiver
from new_link import NewSender, NewReceiver


def run_both(key):
    """Run old and new on the same scenario and the same trace."""
    sc = SCENARIOS[key]
    trace = generate_trace(sc)
    old = run(sc, trace, OldSender, OldReceiver, name="old")
    new = run(sc, trace, NewSender, NewReceiver, name="new")
    return old, new


class TestHarness(unittest.TestCase):

    def test_run_is_deterministic(self):
        sc = SCENARIOS["lossy"]
        a = run(sc, generate_trace(sc), NewSender, NewReceiver)
        b = run(sc, generate_trace(sc), NewSender, NewReceiver)
        self.assertEqual(a.summary, b.summary)
        self.assertEqual(a.series, b.series)

    def test_fire_and_forget_on_clean_channel(self):
        sc = SCENARIOS["clean"]
        s = run(sc, generate_trace(sc), FireAndForgetSender, AcceptAllReceiver).summary
        self.assertEqual(s["cmd_delivered"], s["commands"])
        self.assertEqual(s["drive_delivered"], s["drives"])


class TestOldVsNew(unittest.TestCase):

    def test_same_workload(self):
        old, new = run_both("lossy")
        for key in ("commands", "drives"):
            self.assertEqual(old.summary[key], new.summary[key])

    def test_new_is_clean_under_stress(self):
        _, new = run_both("stress")
        s = new.summary
        self.assertEqual(s["cmd_delivered"], s["commands"])
        for key in ("cmd_duplicates", "cmd_silently_lost", "drive_replays", "drive_stale"):
            self.assertEqual(s[key], 0, key)

    def test_restart(self):
        old, new = run_both("restart")
        self.assertEqual(new.summary["cmd_delivered"], new.summary["commands"])
        self.assertGreater(old.summary["cmd_silently_lost"], 0)

    def test_sender_state(self):
        old, new = run_both("clean")
        self.assertEqual(new.summary["final_sender_state"], 0)
        self.assertGreater(old.summary["final_sender_state"], 0)
        traffic = old.series["sender_state"][:int(SCENARIOS["clean"].duration_s)]
        self.assertEqual(traffic, sorted(traffic))      # old only grows


if __name__ == "__main__":
    unittest.main()
