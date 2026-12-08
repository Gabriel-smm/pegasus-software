import contextlib
import io
import unittest

import demo


class TestDemo(unittest.TestCase):
    def test_blackout_new_reports_instead_of_losing(self):
        new, old = demo.run_scenario(demo.SCENARIOS["blackout"], ["new", "old16"])
        self.assertEqual(new.summary["cmd_silently_lost"], 0)
        self.assertGreater(new.summary["cmd_reported_failed"], 0)
        self.assertGreater(old.summary["cmd_silently_lost"], 0)

    def test_cli_runs(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            demo.main(["--list"])
            demo.main(["clean", "-p", "new"])
        self.assertIn("blackout", out.getvalue())
        self.assertIn("CLEAN", out.getvalue())

    def test_unknown_scenario_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            demo.main(["nope"])


if __name__ == "__main__":
    unittest.main()
