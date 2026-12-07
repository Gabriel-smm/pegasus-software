"""Duplicate-suppression window for the redesigned receiver.

Remembers the last N message ids so a resent packet that was already
delivered is ACKed again but not delivered twice. Combines a ring buffer
(fixed capacity, evicts the oldest id in O(1)) with a set (O(1) membership
test).

The window knows nothing about sessions. The receiver compares pkt.session
with its current session and calls reset() when a new one starts:

    if pkt.session != current_session: window.reset(); current_session = ...
    if window.contains(pkt.msg_id):    duplicate -> deliver=False, ACK
    else:                              window.add(pkt.msg_id); deliver=True, ACK

Choosing N:
  * Not too small: every message that can arrive while a resend is still
    pending must fit. Roughly msgs/s x longest time to a last resend
    (~10.5 msg/s x a few seconds = 30-50 ids).
  * Not too big: an id must be evicted before the 16-bit counter wraps and
    reuses it, otherwise a fresh message looks like a duplicate (the old
    bug). So N << 65536. N = 1024 fits both limits.
  A resend that arrives after its id was evicted is delivered twice: that is
  the trade-off accepted for fixed memory.

Complexity: contains / add (with eviction) O(1) average; reset O(N);
memory O(N), fixed, unlike the old receiver's set that never forgets.

Why not deque(maxlen=N)? It drops the oldest item silently, but we must know
which id fell out so we can remove it from the set. The ring buffer makes the
eviction explicit.
"""

DEFAULT_CAPACITY = 1024


class DedupWindow:
    """Ring buffer + set holding the last `capacity` message ids.

    State:
        buf:  list of length N, None in unused slots. Never grows or shrinks.
        next: index of the slot to write next. Once the buffer is full this
              slot also holds the oldest id.
        seen: set of the same ids as buf, for O(1) contains.

    Invariant: seen == {x for x in buf if x is not None} and len(seen) <= N.

    Precondition for add(id): id is not already in the window (the receiver
    calls contains first). If the same id were in buf twice, evicting one
    copy would remove it from seen while the other copy was still in buf,
    breaking the invariant.
    """

    def __init__(self, capacity=DEFAULT_CAPACITY):
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = capacity
        self.buf = [None] * capacity
        self.next = 0
        self.seen = set()

    def contains(self, msg_id):
        """True if msg_id is one of the last N ids added. O(1) average."""
        return msg_id in self.seen

    def add(self, msg_id):
        """Record msg_id, evicting the oldest id if the window is full.

        Precondition: not self.contains(msg_id). O(1) average.
        """
        oldest = self.buf[self.next]
        if oldest is not None:
            self.seen.remove(oldest)
        self.buf[self.next] = msg_id
        self.seen.add(msg_id)
        self.next = (self.next + 1) % self.capacity

    def reset(self):
        """Forget every id (new sender session). O(N), but rare."""
        self.seen.clear()
        for i in range(self.capacity):
            self.buf[i] = None
        self.next = 0

    def state_size(self):
        """Number of ids currently remembered (for scoring)."""
        return len(self.seen)

    def __len__(self):
        return len(self.seen)

    def __contains__(self, msg_id):
        return self.contains(msg_id)
