"""Redesigned Domer Rover link logic built on class data structures.

NewSender keeps unacknowledged messages in a min-heap of resend deadlines
(heap.py) and uses wrap-safe sequence-number comparison. NewReceiver
suppresses duplicates with the ring buffer + set window from dedup.py and
resets it when the sender's session id changes.

Interface required by sim.py:

    Sender
        submit(event, now_ms)        the UI hands over a new message (workload.Event)
        poll(now_ms) -> [Packet]     packets to put on the air now (new + resends)
        on_ack(packet, now_ms)       an ACK arrived from the rover
        take_failed() -> [uid]       uids given up on since the last call
        state_size() -> int          entries held in tracking structures

    Receiver
        on_packet(packet, now_ms) -> (deliver: bool, ack: Packet | None)
                                     deliver=True passes the message to the rover app
        state_size() -> int
"""

# TODO: wrap-safe sequence number helpers (next id, "newer than" comparison)
# TODO: NewSender(incarnation) using heap.py for resend deadlines
# TODO: NewReceiver using dedup.DedupWindow
