"""Unit tests for dedup.py (ring buffer + set dedup window).

Covers membership before/after add, eviction of the oldest id at capacity,
the bound len(seen) <= N, reset, and wraparound over several laps.
"""
import unittest

from dedup import DedupWindow


class TestDedupWindow(unittest.TestCase):
    def check_invariant(self, w):
        """seen must equal the non-None values in buf, and never exceed N."""
        self.assertEqual(w.seen, {x for x in w.buf if x is not None})
        self.assertLessEqual(len(w.seen), w.capacity)
        self.assertEqual(len(w.buf), w.capacity)

    def test_rejects_bad_capacity(self):
        with self.assertRaises(ValueError):
            DedupWindow(0)

    def test_new_id_contains_before_and_after_add(self):
        w = DedupWindow(4)
        self.assertFalse(w.contains(7))
        w.add(7)
        self.assertTrue(w.contains(7))
        self.assertIn(7, w)
        self.assertEqual(len(w), 1)
        self.check_invariant(w)

    def test_evicts_oldest_after_n_plus_one_adds(self):
        n = 5
        w = DedupWindow(n)
        for i in range(n + 1):
            w.add(i)
        self.assertFalse(w.contains(0))
        self.assertTrue(w.contains(1))
        self.assertTrue(w.contains(n))
        self.check_invariant(w)

    def test_size_never_exceeds_capacity(self):
        n = 8
        w = DedupWindow(n)
        for i in range(10 * n):
            w.add(i)
            self.assertLessEqual(len(w), n)
            self.check_invariant(w)
        self.assertEqual(len(w), n)

    def test_reset_forgets_everything(self):
        n = 4
        w = DedupWindow(n)
        for i in range(n + 2):
            w.add(i)
        w.reset()
        self.assertEqual(len(w), 0)
        self.assertEqual(w.next, 0)
        self.assertEqual(w.buf, [None] * n)
        for i in range(n + 2):
            self.assertFalse(w.contains(i))
        # Adding works again from slot 0.
        w.add(100)
        self.assertEqual(w.buf[0], 100)
        self.assertEqual(w.next, 1)
        self.assertTrue(w.contains(100))
        self.check_invariant(w)

    def test_wraparound_holds_exactly_last_n(self):
        n = 6
        w = DedupWindow(n)
        for i in range(3 * n):
            w.add(i)
        self.assertEqual(w.seen, set(range(2 * n, 3 * n)))
        for i in range(2 * n):
            self.assertFalse(w.contains(i))
        self.assertEqual(w.next, 0)  # 3N adds land back on slot 0
        self.check_invariant(w)

    def test_evicted_id_can_be_added_again(self):
        # A wrapped 16-bit id that has left the window is treated as new.
        w = DedupWindow(2)
        w.add(1)
        w.add(2)
        w.add(3)  # evicts 1
        self.assertFalse(w.contains(1))
        w.add(1)  # evicts 2
        self.assertTrue(w.contains(1))
        self.assertFalse(w.contains(2))
        self.check_invariant(w)

    def test_state_size_matches_len(self):
        w = DedupWindow(3)
        for i in range(5):
            w.add(i)
            self.assertEqual(w.state_size(), len(w))


if __name__ == "__main__":
    unittest.main()
