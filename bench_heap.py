"""Benchmark: old link (old_link.py) vs new link (new_link.py).

Part A times the hot paths in isolation as the number of messages grows:
    receiver  n command packets, each delivered twice (original + duplicate)
    sender    one command per 10 ms tick; 90% are ACKed right away, 10% are
              lost for good (old resends them forever, new gives up)
and reports microseconds per message and the final state_size().

Part B times one full sim.run() per scenario for both links.

The old link uses id_bits=32 in Part A so its ID overflow does not cut the
run short: Part A measures speed and memory, not the overflow bug.
"""
import timeit

from sim import run, make_ack
from workload import SCENARIOS, generate_trace, Event, COMMAND, HEADER_BYTES, PAYLOAD_BYTES
from old_link import OldSender, OldReceiver
from new_link import NewSender, NewReceiver

SIZES = [1_000, 10_000, 65_536, 200_000]
REPEAT = 3
CMD_SIZE = HEADER_BYTES + PAYLOAD_BYTES[COMMAND]


def old_sender():
    return OldSender(id_bits=32)


def old_receiver():
    return OldReceiver(id_bits=32)


def receiver_bench(make_sender, make_receiver, n):
    """Feed n command packets, each twice. Returns the receiver."""
    sender = make_sender()
    for uid in range(n):
        sender.submit(Event(0, uid, COMMAND, CMD_SIZE), 0)
    packets = sender.poll(0)

    def work():
        receiver = make_receiver()
        for pkt in packets:
            receiver.on_packet(pkt, 0)
            receiver.on_packet(pkt, 0)          # duplicate
        return receiver

    secs = min(timeit.repeat(work, number=1, repeat=REPEAT))
    return secs, work().state_size()


def sender_bench(make_sender, n):
    """One command per tick, ACK 9 out of 10 first sends immediately."""
    def work():
        sender = make_sender()
        for uid in range(n):
            now = uid * 10
            sender.submit(Event(now, uid, COMMAND, CMD_SIZE), now)
            for pkt in sender.poll(now):
                if pkt.uid % 10 != 0:           # 10% are never ACKed
                    sender.on_ack(make_ack(pkt), now)
            sender.take_failed()
        return sender

    secs = min(timeit.repeat(work, number=1, repeat=REPEAT))
    return secs, work().state_size()


def part_a():
    print("Part A: per-message cost and final state (min of "
          f"{REPEAT} runs)\n")
    print(f"{'bench':10s}{'n':>9s}{'old us/msg':>13s}{'new us/msg':>13s}"
          f"{'old state':>12s}{'new state':>12s}")
    for n in SIZES:
        rows = [
            ("receiver", receiver_bench(old_sender, old_receiver, n),
                         receiver_bench(NewSender, NewReceiver, n)),
            ("sender", sender_bench(old_sender, n), sender_bench(NewSender, n)),
        ]
        for name, (old_s, old_state), (new_s, new_state) in rows:
            print(f"{name:10s}{n:>9d}{old_s / n * 1e6:>13.2f}{new_s / n * 1e6:>13.2f}"
                  f"{old_state:>12d}{new_state:>12d}")


def part_b():
    print(f"\nPart B: one full sim.run() per scenario (min of {REPEAT} runs)\n")
    print(f"{'scenario':10s}{'old s':>9s}{'new s':>9s}"
          f"{'old sender':>12s}{'new sender':>12s}{'old recv':>10s}{'new recv':>10s}")
    for key, sc in SCENARIOS.items():
        trace = generate_trace(sc)
        times, results = {}, {}
        for name, make_s, make_r in (("old", OldSender, OldReceiver),
                                     ("new", NewSender, NewReceiver)):
            times[name] = min(timeit.repeat(
                lambda: run(sc, trace, make_s, make_r), number=1, repeat=REPEAT))
            results[name] = run(sc, trace, make_s, make_r).summary
        old, new = results["old"], results["new"]
        print(f"{key:10s}{times['old']:>9.3f}{times['new']:>9.3f}"
              f"{old['final_sender_state']:>12d}{new['final_sender_state']:>12d}"
              f"{old['final_receiver_state']:>10d}{new['final_receiver_state']:>10d}")


if __name__ == "__main__":
    part_a()
    part_b()
