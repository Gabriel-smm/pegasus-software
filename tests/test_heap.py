"""Unit tests for heap.py (HW09 heap used for resend deadlines).

Covers the generic heap (insert/remove, checked against heapq) and the
resend-deadline API used by NewSender: push, peek, peek_deadline, pop_due.
"""
import heapq
import random
import unittest

from heap import MinHeap


class Uncomparable:
    """Entry stand-in that raises if the heap ever compares it."""

    def __init__(self, name):
        self.name = name

    def __lt__(self, other):
        raise AssertionError("heap compared entries")

    __gt__ = __le__ = __ge__ = __lt__

    def __repr__(self):
        return f"Uncomparable({self.name!r})"


class EmptyHeapTests(unittest.TestCase):

    def test_len_zero(self):
        self.assertEqual(len(MinHeap()), 0)

    def test_peek_none(self):
        self.assertIsNone(MinHeap().peek())

    def test_peek_deadline_none(self):
        self.assertIsNone(MinHeap().peek_deadline())

    def test_pop_due_empty(self):
        self.assertEqual(MinHeap().pop_due(0), [])
        self.assertEqual(MinHeap().pop_due(10**9), [])


class GenericHeapTests(unittest.TestCase):

    def test_remove_returns_sorted(self):
        h = MinHeap()
        values = [5, 3, 8, 1, 9, 2, 7]
        for v in values:
            h.insert(v)
        self.assertEqual([h.remove() for _ in values], sorted(values))
        self.assertEqual(len(h), 0)

    def test_duplicates(self):
        h = MinHeap()
        for v in [4, 4, 1, 4, 1]:
            h.insert(v)
        self.assertEqual([h.remove() for _ in range(5)], [1, 1, 4, 4, 4])

    def test_matches_heapq_random(self):
        for seed in range(20):
            rng = random.Random(seed)
            h, ref = MinHeap(), []
            for _ in range(500):
                if ref and rng.random() < 0.4:
                    self.assertEqual(h.remove(), heapq.heappop(ref))
                else:
                    v = rng.randint(0, 50)
                    h.insert(v)
                    heapq.heappush(ref, v)
                self.assertEqual(len(h), len(ref))
            while ref:
                self.assertEqual(h.remove(), heapq.heappop(ref))


class DeadlineApiTests(unittest.TestCase):

    def test_peek_returns_min_without_removing(self):
        h = MinHeap()
        h.push(30, "c")
        h.push(10, "a")
        h.push(20, "b")
        self.assertEqual(h.peek_deadline(), 10)
        self.assertEqual(h.peek()[0], 10)
        self.assertEqual(h.peek()[-1], "a")
        self.assertEqual(len(h), 3)

    def test_equal_deadlines_no_crash_and_fifo(self):
        h = MinHeap()
        entries = [Uncomparable(i) for i in range(10)]
        for e in entries:
            h.push(100, e)
        self.assertEqual(h.pop_due(100), entries)

    def test_pop_due_boundary(self):
        h = MinHeap()
        h.push(100, "x")
        self.assertEqual(h.pop_due(99), [])
        self.assertEqual(len(h), 1)
        self.assertEqual(h.pop_due(100), ["x"])
        self.assertEqual(len(h), 0)

    def test_pop_due_future_untouched(self):
        h = MinHeap()
        h.push(101, "later")
        self.assertEqual(h.pop_due(100), [])
        self.assertEqual(h.peek_deadline(), 101)

    def test_pop_due_only_due_in_deadline_order(self):
        h = MinHeap()
        for deadline, name in [(50, "d"), (10, "a"), (40, "c"), (20, "b"), (90, "e")]:
            h.push(deadline, name)
        self.assertEqual(h.pop_due(45), ["a", "b", "c"])
        self.assertEqual(h.peek_deadline(), 50)
        self.assertEqual(len(h), 2)

    def test_push_after_pop_due(self):
        # Sender pattern: pop a due entry, then push it again with a later deadline.
        h = MinHeap()
        h.push(10, "m")
        (entry,) = h.pop_due(10)
        h.push(10 + 200, entry)
        self.assertEqual(h.pop_due(209), [])
        self.assertEqual(h.pop_due(210), ["m"])

    def test_pop_due_matches_sorted_random(self):
        rng = random.Random(1)
        h = MinHeap()
        items = [(rng.randint(0, 1000), i) for i in range(300)]
        for deadline, i in items:
            h.push(deadline, i)
        now = 500
        expected = [i for d, i in sorted(items) if d <= now]
        self.assertEqual(h.pop_due(now), expected)
        self.assertEqual(len(h), len(items) - len(expected))
        self.assertGreater(h.peek_deadline(), now)


if __name__ == "__main__":
    unittest.main()
