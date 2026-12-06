"""Duplicate-suppression window for the redesigned receiver.

Remembers the last N message ids seen in the current sender session so a
resent packet that was already delivered is ACKed again but not delivered
twice. Combines a ring buffer (fixed capacity, evicts the oldest id in O(1))
with a set (O(1) membership test). A packet carrying a new session id means
the sender restarted, so the window is cleared.
"""

# TODO: class DedupWindow(capacity)
# TODO:   ring buffer (fixed-size list + head index) holding the last `capacity` ids
# TODO:   set mirroring the ring buffer contents for O(1) lookups
# TODO:   seen(session, msg_id) -> bool: True if duplicate, otherwise record it
# TODO:   on a new session id, reset the ring buffer and the set
# TODO:   __len__ / state_size() for scoring
