"""Run the old and new links side by side and print comparison tables.

Every protocol runs on the SAME trace and the SAME scenario, so differences
come from the protocol logic alone. Protocols:
    new     NewSender/NewReceiver (heap resends, dedup window, wrap-safe seqs)
    old16   OldSender/OldReceiver with the real 16-bit IDs
    old8    the same logic with 8-bit IDs, so ID overflow shows up quickly
    ff      sim.py's fire-and-forget placeholder (send once, no ACKs), as a baseline

Usage:
    python demo.py                          all scenarios, all protocols
    python demo.py blackout outage          only these scenarios
    python demo.py blackout -p new old16    only these protocols
    python demo.py --list                   list the scenarios
    python demo.py --seed 7                 override the random seed
"""
import argparse
from dataclasses import replace

from sim import run, FireAndForgetSender, AcceptAllReceiver
from workload import SCENARIOS as BASE_SCENARIOS, Scenario, generate_trace
from old_link import OldSender, OldReceiver
from new_link import NewSender, NewReceiver


# A 15 s total outage: longer than the new sender's give-up window (~12 s),
# so some commands cannot be delivered by anyone. The question is whether
# the protocol reports them as failed or loses them silently.
SCENARIOS = {
    **BASE_SCENARIOS,
    "blackout": Scenario("blackout", loss=0.05, outages=[(20, 35)]),
}


def old8_sender(incarnation):
    return OldSender(incarnation, id_bits=8)


def old8_receiver():
    return OldReceiver(id_bits=8)


PROTOCOLS = {
    "new":   (NewSender, NewReceiver),
    "old16": (OldSender, OldReceiver),
    "old8":  (old8_sender, old8_receiver),
    "ff":    (FireAndForgetSender, AcceptAllReceiver),
}

# (heading, [(label, summary key)]). A tuple key means "a / b".
GROUPS = [
    ("Reliable commands", [
        ("sent", "commands"),
        ("delivered", "cmd_delivered"),
        ("duplicates", "cmd_duplicates"),
        ("reported failed", "cmd_reported_failed"),
        ("silently lost", "cmd_silently_lost"),
        ("latency p50 / p95 (ms)", ("cmd_latency_p50_ms", "cmd_latency_p95_ms")),
    ]),
    ("Drive stream", [
        ("sent", "drives"),
        ("delivered", "drive_delivered"),
        ("replays", "drive_replays"),
        ("stale (> 250 ms)", "drive_stale"),
    ]),
    ("Channel / memory", [
        ("uplink packets", "uplink_packets"),
        ("uplink bytes", "uplink_bytes"),
        ("max uplink backlog", "uplink_max_backlog"),
        ("final sender state", "final_sender_state"),
        ("final receiver state", "final_receiver_state"),
    ]),
]

# Rows that should be zero for a correct protocol; flagged with "<-" otherwise.
BAD_IF_NONZERO = {"cmd_duplicates", "cmd_silently_lost", "drive_replays", "drive_stale"}

LABEL_W, COL_W = 26, 12


def describe(sc):
    outages = ", ".join(f"{a:g}-{b:g}s" for a, b in sc.outages) or "none"
    restarts = ", ".join(f"{t:g}s" for t in sc.restarts) or "none"
    return (f"loss {sc.loss:.0%}  |  outages {outages}  |  "
            f"restarts {restarts}  |  {sc.duration_s:g}s  |  seed {sc.seed}")


def cell(summary, key):
    if isinstance(key, tuple):
        return " / ".join(str(summary[k]) for k in key)
    return str(summary[key])


def print_table(sc, results):
    width = LABEL_W + COL_W * len(results) + 4
    line = "=" * max(width, 70)
    print(f"\n{line}\n {sc.name.upper()}   {describe(sc)}\n{line}")
    print(" " * LABEL_W + "".join(f"{r.name:>{COL_W}s}" for r in results))
    for heading, rows in GROUPS:
        print(f" {heading}")
        for label, key in rows:
            cells = "".join(f"{cell(r.summary, key):>{COL_W}s}" for r in results)
            flag = ""
            if key in BAD_IF_NONZERO and any(r.summary[key] for r in results):
                flag = "   <-"
            print(f"   {label:{LABEL_W - 3}s}{cells}{flag}")


def run_scenario(sc, protocols):
    trace = generate_trace(sc)
    return [run(sc, trace, *PROTOCOLS[p], name=p) for p in protocols]


def list_scenarios():
    print(f"{'scenario':10s} description")
    for key, sc in SCENARIOS.items():
        print(f"{key:10s} {describe(sc)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Old vs new Domer Rover link, side by side.")
    ap.add_argument("scenarios", nargs="*", metavar="SCENARIO",
                    help=f"one or more of: {', '.join(SCENARIOS)} (default: all)")
    ap.add_argument("-p", "--protocols", nargs="+", choices=list(PROTOCOLS),
                    default=list(PROTOCOLS), help="protocols to compare (default: all)")
    ap.add_argument("--seed", type=int, help="override the scenario seed")
    ap.add_argument("--list", action="store_true", help="list scenarios and exit")
    args = ap.parse_args(argv)
    unknown = [s for s in args.scenarios if s not in SCENARIOS]
    if unknown:
        ap.error(f"unknown scenario(s): {', '.join(unknown)} "
                 f"(choose from {', '.join(SCENARIOS)})")

    if args.list:
        list_scenarios()
        return

    for key in args.scenarios or SCENARIOS:
        sc = SCENARIOS[key]
        if args.seed is not None:
            sc = replace(sc, seed=args.seed)
        print_table(sc, run_scenario(sc, args.protocols))


if __name__ == "__main__":
    main()
