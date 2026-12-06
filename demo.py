"""Run the old and new links on every scenario and print comparison tables.

For each scenario in workload.SCENARIOS, generate (or load) the trace, run
sim.run() once with OldSender/OldReceiver and once with NewSender/NewReceiver,
and print the results side by side with sim.compare().
"""

# TODO: import scenarios/traces from workload and run/compare from sim
# TODO: loop over scenarios, run old vs new on the same trace
# TODO: print a compare() table per scenario
# TODO: (optional) save plots to plots/
