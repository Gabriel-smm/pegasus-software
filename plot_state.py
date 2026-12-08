"""Plot sender state over time, old vs new, on the long and blackout scenarios.

Sender state = entries held in the sender's tracking structures
(state_size()), sampled once per simulated second by sim.run().

Usage:
    python plot_state.py            writes plots/sender_state.png
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from demo import SCENARIOS, run_scenario

OUT = os.path.join("plots", "sender_state.png")
PANELS = ["long", "blackout"]
STYLE = {                       # protocol -> (label, colour)
    "old16": ("old", "#f47230"),
    "new":   ("new", "#257de0"),
}
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def draw(ax, sc, results):
    for sc_start, sc_end in sc.outages:
        ax.axvspan(sc_start, sc_end, color="#bbbbbb", alpha=0.25, lw=0)
        ax.text((sc_start + sc_end) / 2, 0.97, "outage", transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=9, color=MUTED)

    if sc.drain_s:
        ax.axvline(sc.duration_s, color="#bbbbbb", lw=1, ls=":")
        ax.text(sc.duration_s, 0.5, " traffic ends", transform=ax.get_xaxis_transform(),
                ha="left", va="center", fontsize=9, color=MUTED, rotation=90)

    for r in results:
        label, colour = STYLE[r.name]
        t, s = r.series["t_s"], r.series["sender_state"]
        ax.plot(t, s, color=colour, lw=2, label=label, solid_capstyle="round")
        peak = max(s)
        note = f"{label}: {s[-1]:,} at end" if r.name == "old16" else \
               f"{label}: peak {peak}, {s[-1]} at end"
        y = s[-1] if r.name == "old16" else 0
        ax.annotate(note, xy=(t[-1], y), xytext=(-6, 8), textcoords="offset points",
                    ha="right", va="bottom", fontsize=10, color=TEXT)

    ax.set_title(f"{sc.name}  ({sc.duration_s:g} s, loss {sc.loss:.0%})",
                 loc="left", fontsize=11, color=TEXT)
    ax.set_xlabel("simulated time (s)", color=MUTED)
    ax.set_xlim(0, results[0].series["t_s"][-1])
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#bbbbbb")
    ax.tick_params(colors=MUTED)
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))


def main():
    fig, axes = plt.subplots(1, len(PANELS), figsize=(12, 4.5))
    for ax, key in zip(axes, PANELS):
        sc = SCENARIOS[key]
        draw(ax, sc, run_scenario(sc, list(STYLE)))
    axes[0].set_ylabel("sender state (entries)", color=MUTED)
    axes[0].legend(frameon=False, loc="upper left")
    fig.suptitle("Old sender state grows without bound; new sender stays near zero",
                 x=0.01, ha="left", fontsize=13, color=TEXT)
    fig.tight_layout()
    os.makedirs("plots", exist_ok=True)
    fig.savefig(OUT, dpi=150)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
