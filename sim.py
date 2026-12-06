"""Simulation harness: a lossy radio channel plus a runner that scores a protocol.

A "protocol" is a pair of objects, a sender (base station) and a receiver
(rover). Any class with these methods can be plugged in:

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

The runner never looks inside them. Restarts are simulated by replacing the
sender with make_sender(incarnation), so all of its state is lost.
"""
from dataclasses import dataclass
from collections import deque
import heapq
import random

from workload import TICK_MS, DRIVE, COMMAND, ACK, HEADER_BYTES, PAYLOAD_BYTES

STALE_MS = 250          # a drive command older than this is stale (harmful)
SLOTS_PER_TICK = 32     # pre-drawn random numbers per tick (see Channel)


@dataclass
class Packet:
    session: int            # sender incarnation id (old protocol: always 0)
    msg_id: int             # protocol sequence number
    kind: str               # DRIVE, COMMAND or ACK
    size: int               # bytes on air
    uid: int = -1           # ground-truth payload, used only for scoring
    ack_of: int = -1        # for ACKs: msg_id being acknowledged


def make_ack(pkt, msg_id=0):
    return Packet(pkt.session, msg_id, ACK, HEADER_BYTES + PAYLOAD_BYTES[ACK],
                  ack_of=pkt.msg_id)


class Channel:
    """One direction of the radio.

    - Bandwidth: packets wait in a FIFO until there is airtime for them, so a
      protocol that floods resends delays its own fresh traffic.
    - Loss: each transmitted packet is dropped with probability `loss`, and
      everything is dropped during an outage.
    - Fairness: drop and jitter decisions come from random numbers drawn per
      (tick, slot) from a stream that depends only on the scenario seed and the
      direction. Two protocols run on the same scenario therefore face the same
      "bad moments", even if they send different numbers of packets.
    """

    def __init__(self, sc, direction):
        self.sc = sc
        self.rng = random.Random(f"channel:{sc.seed}:{direction}")
        self.per_tick = sc.bandwidth_Bps * TICK_MS / 1000
        self.budget = 0.0
        self.queue = deque()
        self.in_flight = []          # heap of (arrival_ms, seq, packet)
        self.seq = 0
        self.sent_bytes = self.sent_packets = self.dropped = 0
        self.max_backlog = 0

    def send(self, pkt):
        self.queue.append(pkt)
        self.max_backlog = max(self.max_backlog, len(self.queue))

    def step(self, now_ms):
        """Transmit as much of the queue as this tick's airtime allows."""
        draws = [self.rng.random() for _ in range(2 * SLOTS_PER_TICK)]
        self.budget = min(self.budget + self.per_tick, 4 * self.per_tick)
        slot = 0
        while self.queue and self.queue[0].size <= self.budget:
            pkt = self.queue.popleft()
            self.budget -= pkt.size
            self.sent_bytes += pkt.size
            self.sent_packets += 1
            u_drop, u_jit = draws[2 * slot % len(draws)], draws[(2 * slot + 1) % len(draws)]
            slot += 1
            if self.sc.in_outage(now_ms) or u_drop < self.sc.loss:
                self.dropped += 1
                continue
            arrive = now_ms + self.sc.latency_ms + int(u_jit * self.sc.jitter_ms)
            heapq.heappush(self.in_flight, (arrive, self.seq, pkt))
            self.seq += 1

    def arrivals(self, now_ms):
        out = []
        while self.in_flight and self.in_flight[0][0] <= now_ms:
            out.append(heapq.heappop(self.in_flight)[2])
        return out


@dataclass
class Result:
    name: str
    summary: dict
    series: dict            # time series sampled once per simulated second


def run(sc, trace, make_sender, make_receiver, name="protocol"):
    """Run one protocol through one scenario and score it."""
    up, down = Channel(sc, "up"), Channel(sc, "down")
    incarnation = 0
    sender, receiver = make_sender(incarnation), make_receiver()

    created = {e.uid: e for e in trace}
    deliveries = {}                     # uid -> number of times delivered
    first_latency = {}                  # uid -> ms from creation to first delivery
    stale = 0                           # drive deliveries older than STALE_MS
    failed = set()
    restart_ms = {int(t * 1000) for t in sc.restarts}
    series = {"t_s": [], "sender_state": [], "receiver_state": [], "backlog": []}

    i, end_ms = 0, int((sc.duration_s + sc.drain_s) * 1000)
    for now in range(0, end_ms, TICK_MS):
        if now in restart_ms:
            incarnation += 1
            sender = make_sender(incarnation)

        while i < len(trace) and trace[i].t_ms <= now:
            sender.submit(trace[i], now)
            i += 1

        for pkt in sender.poll(now):
            up.send(pkt)
        up.step(now)
        down.step(now)

        for pkt in up.arrivals(now):
            deliver, ack = receiver.on_packet(pkt, now)
            if ack is not None:
                down.send(ack)
            if deliver and pkt.uid >= 0:
                deliveries[pkt.uid] = deliveries.get(pkt.uid, 0) + 1
                age = now - created[pkt.uid].t_ms
                first_latency.setdefault(pkt.uid, age)
                if pkt.kind == DRIVE and age > STALE_MS:
                    stale += 1

        for ack in down.arrivals(now):
            sender.on_ack(ack, now)
        failed.update(sender.take_failed())

        if now % 1000 == 0:
            series["t_s"].append(now / 1000)
            series["sender_state"].append(sender.state_size())
            series["receiver_state"].append(receiver.state_size())
            series["backlog"].append(len(up.queue))

    return Result(name, _score(trace, deliveries, first_latency, stale, failed,
                               up, down, sender, receiver), series)


def _score(trace, deliveries, first_latency, stale, failed, up, down, sender, receiver):
    cmds = [e.uid for e in trace if e.kind == COMMAND]
    drives = [e.uid for e in trace if e.kind == DRIVE]
    cmd_lat = sorted(first_latency[u] for u in cmds if u in first_latency)

    def pct(p):
        return cmd_lat[min(len(cmd_lat) - 1, int(p * len(cmd_lat)))] if cmd_lat else None

    return {
        "commands": len(cmds),
        "cmd_delivered": sum(u in deliveries for u in cmds),
        "cmd_duplicates": sum(deliveries.get(u, 0) - 1 for u in cmds if u in deliveries),
        "cmd_reported_failed": sum(u in failed and u not in deliveries for u in cmds),
        "cmd_silently_lost": sum(u not in deliveries and u not in failed for u in cmds),
        "cmd_latency_p50_ms": pct(0.50),
        "cmd_latency_p95_ms": pct(0.95),
        "drives": len(drives),
        "drive_delivered": sum(u in deliveries for u in drives),
        "drive_replays": sum(deliveries.get(u, 0) - 1 for u in drives if u in deliveries),
        "drive_stale": stale,
        "uplink_packets": up.sent_packets,
        "uplink_bytes": up.sent_bytes,
        "uplink_max_backlog": up.max_backlog,
        "final_sender_state": sender.state_size(),
        "final_receiver_state": receiver.state_size(),
    }


def compare(results):
    """Print summaries side by side."""
    keys = list(results[0].summary)
    width = max(12, *(len(r.name) for r in results))
    print(f"{'':24s}" + "".join(f"{r.name:>{width + 2}s}" for r in results))
    for k in keys:
        print(f"{k:24s}" + "".join(f"{str(r.summary[k]):>{width + 2}s}" for r in results))


# --------------------------------------------------------------------------
# Placeholder protocol, only to check the harness. Replace with old/new links.
# --------------------------------------------------------------------------
class FireAndForgetSender:
    """Sends every message once. No ACKs, no resends, no state."""

    def __init__(self, incarnation=0):
        self.out, self.next_id = [], 0

    def submit(self, e, now):
        self.out.append(Packet(0, self.next_id, e.kind, e.size, uid=e.uid))
        self.next_id = (self.next_id + 1) % 65536

    def poll(self, now):
        out, self.out = self.out, []
        return out

    def on_ack(self, pkt, now): pass
    def take_failed(self): return []
    def state_size(self): return 0


class AcceptAllReceiver:
    def on_packet(self, pkt, now): return True, None
    def state_size(self): return 0


if __name__ == "__main__":
    from workload import SCENARIOS, generate_trace
    for key in ("clean", "lossy", "outage"):
        sc = SCENARIOS[key]
        tr = generate_trace(sc)
        r = run(sc, tr, FireAndForgetSender, AcceptAllReceiver, name=key)
        print(f"{key:8s} commands {r.summary['cmd_delivered']}/{r.summary['commands']}"
              f"  drives {r.summary['drive_delivered']}/{r.summary['drives']}"
              f"  p50 {r.summary['cmd_latency_p50_ms']} ms")
