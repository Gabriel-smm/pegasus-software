"""Run the old and new links on every scenario and print comparison tables.

For each scenario in workload.SCENARIOS, generate the trace and run sim.run()
on the SAME trace and scenario with:
    new          NewSender/NewReceiver (heap resends, dedup window, wrap-safe seqs)
    old16        OldSender/OldReceiver with the real 16-bit IDs
    old8         the same logic with 8-bit IDs, so ID overflow shows up quickly
    fire&forget  sim.py's placeholder (send once, no ACKs), as a baseline
then print the results side by side with sim.compare().
"""
from sim import run, compare, FireAndForgetSender, AcceptAllReceiver
from workload import SCENARIOS, generate_trace
from old_link import OldSender, OldReceiver
from new_link import NewSender, NewReceiver


def old8_sender(incarnation):
    return OldSender(incarnation, id_bits=8)


def old8_receiver():
    return OldReceiver(id_bits=8)


def main():
    for key, sc in SCENARIOS.items():
        trace = generate_trace(sc)
        results = [
            run(sc, trace, NewSender, NewReceiver, name="new"),
            run(sc, trace, OldSender, OldReceiver, name="old16"),
            run(sc, trace, old8_sender, old8_receiver, name="old8"),
            run(sc, trace, FireAndForgetSender, AcceptAllReceiver, name="fire&forget"),
        ]
        print(f"\n=== {key}: loss={sc.loss} outages={sc.outages} "
              f"restarts={sc.restarts} duration={sc.duration_s}s ===")
        compare(results)


if __name__ == "__main__":
    main()
