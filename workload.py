"""Traffic and channel conditions for the simulation.

Fairness rule: the old and the new protocol are always run on the SAME trace
(same messages at the same times) and the SAME scenario (same loss rate,
outages and restarts, same random seed). Only the protocol logic differs.

Model (kept deliberately simple):
- One direction of data: base station -> rover. ACKs flow back rover -> base.
- Two kinds of messages:
    "drive"   : stream traffic (joystick commands at 10 Hz). Only the newest
                one matters; an old one arriving late is harmful.
    "command" : reliable traffic (mode change, goal, file request). Must be
                delivered exactly once, or reported as failed.
- Time is simulated in 10 ms ticks. Nothing reads the real clock.

Run `python workload.py` to write every preset trace to traces/*.json.
"""
from dataclasses import dataclass, field, asdict
import json
import os
import random

TICK_MS = 10

DRIVE = "drive"
COMMAND = "command"
ACK = "ack"

HEADER_BYTES = 9                        # phoenix header (8) + XOR checksum (1)
PAYLOAD_BYTES = {DRIVE: 8, COMMAND: 16, ACK: 2}


@dataclass(frozen=True)
class Event:
    """One message the base-station UI wants to send."""
    t_ms: int       # when the UI creates it
    uid: int        # ground-truth id, used ONLY for scoring (think: the payload)
    kind: str       # DRIVE or COMMAND
    size: int       # bytes on air, header included


@dataclass
class Scenario:
    name: str
    seed: int = 1
    duration_s: float = 60.0
    drive_hz: float = 10.0               # joystick rate
    command_every_s: float = 2.0         # mean gap between reliable commands
    loss: float = 0.0                    # per-packet drop probability, each way
    latency_ms: int = 60                 # one-way radio latency
    jitter_ms: int = 20                  # + uniform(0, jitter)
    bandwidth_Bps: int = 5760            # 57,600 baud ~ 5,760 bytes/s
    outages: list = field(default_factory=list)    # [(start_s, end_s), ...]
    restarts: list = field(default_factory=list)   # [t_s, ...] base station restarts
    drain_s: float = 15.0                # quiet time at the end for resends to finish

    def in_outage(self, now_ms):
        return any(a * 1000 <= now_ms < b * 1000 for a, b in self.outages)


SCENARIOS = {
    "clean":   Scenario("clean"),
    "lossy":   Scenario("lossy", loss=0.10),
    "outage":  Scenario("outage", loss=0.05, outages=[(20, 23)]),
    "restart": Scenario("restart", loss=0.05, restarts=[30]),
    "long":    Scenario("long", loss=0.05, duration_s=900),
    "stress":  Scenario("stress", loss=0.15, duration_s=120,
                        outages=[(30, 33), (80, 84)], restarts=[60]),
}


def generate_trace(sc):
    """Deterministic list of Events for a scenario (depends only on sc.seed)."""
    rng = random.Random(f"trace:{sc.seed}")
    events = []
    end_ms = int(sc.duration_s * 1000)

    # drive commands: fixed rate
    period = int(1000 / sc.drive_hz)
    for t in range(0, end_ms, period):
        events.append((t, DRIVE))

    # reliable commands: random gaps (exponential, i.e. Poisson arrivals)
    t = rng.expovariate(1 / sc.command_every_s) * 1000
    while t < end_ms:
        events.append((int(t) // TICK_MS * TICK_MS, COMMAND))
        t += rng.expovariate(1 / sc.command_every_s) * 1000

    events.sort()
    return [Event(t, uid, kind, HEADER_BYTES + PAYLOAD_BYTES[kind])
            for uid, (t, kind) in enumerate(events)]


def save(sc, trace, folder="traces"):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{sc.name}.json")
    with open(path, "w") as f:
        json.dump({"scenario": asdict(sc),
                   "events": [asdict(e) for e in trace]}, f)
    return path


def load(path):
    with open(path) as f:
        data = json.load(f)
    sc = data["scenario"]
    sc["outages"] = [tuple(o) for o in sc["outages"]]
    return Scenario(**sc), [Event(**e) for e in data["events"]]


if __name__ == "__main__":
    for sc in SCENARIOS.values():
        trace = generate_trace(sc)
        n_cmd = sum(e.kind == COMMAND for e in trace)
        print(f"{save(sc, trace):24s} {len(trace):6d} messages "
              f"({n_cmd} reliable commands)")
