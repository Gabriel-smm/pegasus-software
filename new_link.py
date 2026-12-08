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

How each old bug (see old_link.py) is fixed
-------------------------------------------
1/2. ID overflow: sequence numbers wrap at 2**16 (seq_next) instead of
     growing until struct.pack fails. Ordering uses seq_newer, which stays
     correct across the wrap.
3/4. Sets that never forget: the receiver keeps a fixed-size DedupWindow and
     the sender forgets a message as soon as it is ACKed or given up on.
5.   One global 1 resend/s timer: every command has its own deadline in a
     min-heap, with exponential backoff, and after MAX_TRIES sends it is
     reported through take_failed() instead of being retried forever.
     Drive commands are sent once and never resent or ACKed: only the newest
     one matters, so the receiver drops a drive that is not newer than the
     last one it delivered.
6.   Restart: the sender stamps every packet with its session (the sim's
     incarnation). A new session resets the receiver's window, and ACKs from
     an older session are ignored by the new sender.
"""
from collections import deque

from dedup import DedupWindow, DEFAULT_CAPACITY
from heap import MinHeap
from sim import Packet, make_ack
from workload import ACK, DRIVE

SEQ_BITS = 16
SEQ_MOD = 1 << SEQ_BITS         # 65536, same ID space as the real ">H" header
RTO_MS = 300                    # first resend timeout: RTT ~ 2 x (60 + 20) ms + queueing
MAX_RTO_MS = 2000               # backoff cap
MAX_TRIES = 8                   # sends per command (~12 s total) before giving up
WINDOW = DEFAULT_CAPACITY       # dedup window size (1024 << 65536, see dedup.py)


def seq_next(s):
    """Next sequence number, wrapping 65535 -> 0."""
    return (s + 1) % SEQ_MOD


def seq_newer(a, b):
    """True if a comes after b, even across the wrap (RFC 1982 serial arithmetic).

    a is newer when it is less than half the ID space ahead of b, so
    seq_newer(0, 65535) is True and seq_newer(65535, 0) is False.
    """
    return 0 < (a - b) % SEQ_MOD < SEQ_MOD // 2


def backoff_ms(tries):
    """Wait after the tries-th send: 300, 600, 1200, then capped at 2000 ms."""
    return min(RTO_MS * 2 ** (tries - 1), MAX_RTO_MS)


class NewSender:
    """Base station side.

    State:
        outbox:  messages submitted but not yet sent (FIFO).
        pending: seq -> [packet, tries] for every command awaiting an ACK.
        resend:  MinHeap of (deadline, seq). Lazy deletion: an ACK only
                 removes the seq from pending; its heap entry is skipped when
                 it comes due. Each pending seq has exactly one live heap entry.

    Complexity: on_ack O(1); poll O(1) when nothing is due (pop_due only
    looks at the root), O(k log n) for k due entries.
    """

    def __init__(self, incarnation=0):
        self.session = incarnation
        self.next_seq = 0
        self.outbox = deque()
        self.pending = {}
        self.resend = MinHeap()
        self.failed = []

    def submit(self, event, now_ms):
        pkt = Packet(self.session, self.next_seq, event.kind, event.size, uid=event.uid)
        self.next_seq = seq_next(self.next_seq)
        self.outbox.append(pkt)

    def poll(self, now_ms):
        out = []

        # New messages, in FIFO order.
        while self.outbox:
            pkt = self.outbox.popleft()
            out.append(pkt)
            if pkt.kind != DRIVE:
                self.pending[pkt.msg_id] = [pkt, 1]
                self.resend.push(now_ms + backoff_ms(1), pkt.msg_id)

        # Resends: only the entries whose deadline has passed.
        for seq in self.resend.pop_due(now_ms):
            entry = self.pending.get(seq)
            if entry is None:
                continue                        # already ACKed (lazy deletion)
            pkt, tries = entry
            if tries >= MAX_TRIES:
                del self.pending[seq]
                self.failed.append(pkt.uid)     # give up, and say so
                continue
            out.append(pkt)
            entry[1] = tries + 1
            self.resend.push(now_ms + backoff_ms(tries + 1), seq)
        return out

    def on_ack(self, packet, now_ms):
        if packet.session != self.session:
            return                              # late ACK from a previous incarnation
        self.pending.pop(packet.ack_of, None)

    def take_failed(self):
        failed, self.failed = self.failed, []
        return failed

    def state_size(self):
        return len(self.pending) + len(self.resend)


class NewReceiver:
    """Rover side: DedupWindow for commands, newest-only for drives."""

    def __init__(self, window=WINDOW):
        self.window = DedupWindow(window)
        self.session = None
        self.last_drive = None                  # seq of the newest drive delivered
        self.ack_seq = 0                        # the rover's own wrapping counter

    def on_packet(self, packet, now_ms):
        if packet.kind == ACK:
            return False, None

        if packet.session != self.session:      # sender restarted: forget the old session
            self.window.reset()
            self.session = packet.session
            self.last_drive = None

        if packet.kind == DRIVE:
            if self.last_drive is not None and not seq_newer(packet.msg_id, self.last_drive):
                return False, None              # older than what the rover already has
            self.last_drive = packet.msg_id
            return True, None                   # drives are never ACKed

        ack = make_ack(packet, self.ack_seq)
        self.ack_seq = seq_next(self.ack_seq)
        if self.window.contains(packet.msg_id):
            return False, ack                   # duplicate: ACK again, don't deliver
        self.window.add(packet.msg_id)
        return True, ack

    def state_size(self):
        return len(self.window)
