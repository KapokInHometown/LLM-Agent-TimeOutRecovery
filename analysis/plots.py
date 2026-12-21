"""Render the measured rates and the projected timeout mixtures from the CSVs."""

import argparse
import csv
from math import nan
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.ticker import MaxNLocator, PercentFormatter

from .mixture import PENALTIES, PRICES
from .tables import FAULTS, POLICIES

INK, GRAY, GRID = "#142D40", "#405669", "#D8E2E9"
COLORS = {"plain": "#B54424", "typed": "#673596", "bounded": "#00766D"}
LABELS = {"plain": "Plain Retry", "typed": "Typed Error Feedback", "bounded": "Bounded Repair"}
LINES = {"plain": "-", "typed": (0, (2, 2)), "bounded": "-"}
MARKS = {"plain": "o", "typed": "s", "bounded": "^"}
FAULT_LABELS = {
    "normal": "No fault", "pre": "Before write", "post": "After write",
    "rate": "Rate limit", "invalid": "Invalid time",
}

mpl.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.0, "pdf.fonttype": 42,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.edgecolor": GRAY, "axes.linewidth": 0.55, "xtick.color": GRAY,
    "ytick.color": GRAY, "text.color": INK, "axes.labelcolor": INK,
    "xtick.labelsize": 7.4, "ytick.labelsize": 7.4, "axes.titlesize": 8.5,
    "axes.titleweight": "bold", "axes.axisbelow": True,
})


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def value(x):
    return nan if x == "N/A" else float(x)


def save(fig, path):
    fig.savefig(path.with_suffix(".pdf"), metadata={"CreationDate": None, "ModDate": None})
    fig.savefig(path.with_suffix(".png"), dpi=360)
    plt.close(fig)


def tradeoff(curves, threshold):
    """The policy markers sit at different prevalence values so ties stay visible."""
    panels = (
        ("success_rate", "Exact success"),
        ("duplicate_rate", "Duplicate bookings"),
        ("tools_per_success", "Tool calls / success"),
    )
    fig, axes = plt.subplots(1, 3, figsize=(5.5, 2.12))
    fig.subplots_adjust(left=.070, right=.970, bottom=.230, top=.731, wspace=.400)
    for ax, (metric, title) in zip(axes, panels):
        ax.set_title(title, pad=5)
        ax.set_xlim(-.02, 1.02)
        ax.set_xticks([0, .5, 1], ["0%", "50%", "100%"])
        ax.tick_params(length=0, pad=3)
        ax.grid(axis="y", color=GRID, lw=.6)
        if metric.endswith("_rate"):
            ax.set_ylim(-.045, 1.045)
            ax.set_yticks([0, .25, .50, .75, 1])
            ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        else:
            ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
            ax.margins(y=.09)
        for i, policy in enumerate(POLICIES):
            series = [r for r in curves if r["policy"] == policy]
            x = [float(r["p"]) for r in series]
            y, lo, hi = ([value(r[metric + suffix]) for r in series]
                         for suffix in ("", "_lo", "_hi"))
            color = COLORS[policy]
            ax.fill_between(x, lo, hi, fc=color, alpha=.12, lw=0)
            ax.plot(x, y, color=color, ls=LINES[policy], lw=1.55,
                    zorder=5 if policy == "typed" else 3)
            ticks = range(i * 2 + 1, len(x), 6)
            ax.scatter([x[j] for j in ticks], [y[j] for j in ticks],
                       marker=MARKS[policy], s=20, color=color, edgecolors="white",
                       linewidths=.5, zorder=6, clip_on=False)
        if metric == "tools_per_success" and threshold["p"] != "N/A":
            x = float(threshold["p"])
            bounded = [r for r in curves if r["policy"] == "bounded"]
            def mixed(field):
                return (1 - x) * float(bounded[0][field]) + x * float(bounded[-1][field])
            ax.axvline(x, ls=(0, (2, 2)), lw=.9, color=GRAY, zorder=2)
            ax.scatter([x], [mixed("mean_tools") / mixed("success_rate")], s=21,
                       color="white", edgecolors=INK, linewidths=1.1, zorder=7)
            ax.text(x, .995, f"{x:.1%}", ha="center", va="top", fontsize=7.3,
                    transform=ax.get_xaxis_transform(), zorder=7,
                    bbox=dict(boxstyle="square,pad=.15", facecolor="white", edgecolor="none"))
    handles = [
        Line2D([], [], lw=1.5, color=COLORS[p], ls=LINES[p], marker=MARKS[p],
               markeredgecolor="white", markeredgewidth=.5, markersize=5.3, label=LABELS[p])
        for p in POLICIES
    ]
    fig.legend(handles=handles, loc="upper center", ncol=3, frameon=False, borderaxespad=.20,
               handletextpad=.45, handlelength=1.95, columnspacing=1.5)
    fig.text(.5, .035, "Post-commit share of timeouts (projected)", ha="center", va="bottom")
    return fig


def breakdown(rows):
    """Two aligned panels share one color scale from 0 to 100 percent."""
    data = {(r["fault"], r["policy"]): r for r in rows}
    fig = plt.figure(figsize=(5.5, 1.87))
    ax = fig.add_axes([0, 0, 1, 1], xlim=(-1.72, 6.26), ylim=(-.07, 6.88))
    ax.axis("off")
    cmap = mpl.colors.LinearSegmentedColormap.from_list(
        "rate", ["#F0F5F6", "#C3DDE5", "#174D6A"])
    for row, fault in enumerate(FAULTS):
        y = 4.5 - row
        ax.text(-.16, y, FAULT_LABELS[fault], ha="right", va="center")
    for offset, metric, label in ((0, "success_rate", "Exact success (%)"),
                                  (3.18, "verified_rate", "Verified success (%)")):
        ax.text(offset + 1.5, 6.42, label, ha="center", va="center",
                fontweight="bold", fontsize=8.7)
        for j, p in enumerate(POLICIES):
            x = offset + j + .5
            ax.text(x, 5.50, p.capitalize(), ha="center", va="center",
                    color=COLORS[p], fontsize=7.7, fontweight="bold")
            for row, fault in enumerate(FAULTS):
                v = float(data[fault, p][metric])
                y = 4.5 - row
                ax.add_patch(Rectangle((x - .487, y - .465), .974, .93,
                                       facecolor=cmap(v), edgecolor="none"))
                number = f"{100 * v:.1f}".removesuffix(".0")
                ax.text(x, y, number, ha="center", va="center", fontsize=8.5,
                        color="white" if v > .79 else INK)
    return fig


def sensitivity(rows):
    """Show projected thresholds for each business loss specification."""
    data = {(float(r["query_price"]), int(r["duplicate_penalty"])): r for r in rows}
    unique = [r for r in rows if r["p"] != "N/A"]
    fixed = bool(unique) and all(r["lo"] == r["p"] == r["hi"] for r in unique)
    fig = plt.figure(figsize=(5.5, 2.18))
    ax = fig.add_axes([0, 0, 1, 1], xlim=(-.99, 3.02), ylim=(-1.13 if fixed else -.65, 5.54))
    ax.axis("off")
    ax.text(-.48, 4.48, "Query price", ha="center", va="center", fontweight="bold")
    ax.text(1.5, 5.13, "Penalty per duplicate episode", ha="center", va="center",
            fontweight="bold", fontsize=8.6)
    for j, penalty in enumerate(PENALTIES):
        ax.text(.5 + j, 4.48, str(penalty), ha="center", va="center", fontweight="bold")
    for i, q in enumerate(PRICES):
        y = 3.5 - i
        ax.text(-.48, y, str(q), ha="center", va="center", fontweight="bold")
        for j, d in enumerate(PENALTIES):
            x = j + .5
            r = data[q, d]
            fill = "#EEF4F7" if i % 2 == 0 else "#F8FAFB"
            ax.add_patch(Rectangle((x - .492, y - .48), .984, .96, facecolor=fill, lw=0))
            if r["p"] == "N/A":
                label = {"left_lower": "Bounded lower", "right_lower": "Retry lower",
                         "equal": "Equal", "undefined": "N/A", "multiple": "Two switches"}
                if fixed and r["status"] == "no_switch":
                    lower = "bounded" if r["direction"] == "left_lower" else "plain"
                    ax.text(x, y + .17, "No switch", ha="center", va="center", fontsize=8.1)
                    ax.add_patch(Rectangle((x - .38, y - .26), .76, .09, lw=0,
                                           facecolor=COLORS[lower]))
                else:
                    ax.text(x, y, label[r["direction"]], ha="center", va="center", fontsize=8)
            else:
                p, lo, hi = (value(r[k]) for k in ("p", "lo", "hi"))
                mark = "*" if r["status"] == "unstable" else ""
                ax.text(x, y + .17, f"{p:.1%}{mark}", ha="center", va="center",
                        fontweight="bold", fontsize=8.4)
                if fixed:
                    # Show the two cost regions instead of printing each estimate three times.
                    low, high = ("plain", "bounded") if r["direction"] == "left_lower_above" \
                        else ("bounded", "plain")
                    for start, end, policy in ((0, p, low), (p, 1, high)):
                        ax.add_patch(Rectangle((x - .38 + start * .76, y - .26),
                                               (end - start) * .76, .09, lw=0,
                                               facecolor=COLORS[policy]))
                else:
                    ci = f"[{lo:.1%}, {hi:.1%}]" if r["lo"] != "N/A" else "No bootstrap switch"
                    ax.text(x, y - .22, ci, ha="center", va="center", fontsize=7.2, color=GRAY)
    note = "Post-commit share at equal loss per success  ·  Conditional 95% intervals"
    if fixed:
        note = "Post-commit share at equal loss per success  ·  All 95% intervals have zero width"
        ax.text(-.73, -.31, "Bars span 0% to 100%", ha="left", va="center", color=GRAY, fontsize=7.5)
        for x, key in ((.29, "plain"), (1.42, "bounded")):
            ax.add_patch(Rectangle((x, -.356), .14, .09, lw=0, facecolor=COLORS[key]))
            ax.text(x + .18, -.31, f"{key.capitalize()} costs less", ha="left", va="center",
                    fontsize=7.5)
    if any(r["status"] == "unstable" for r in rows):
        note = "Conditional 95% intervals  ·  * Fewer than 95% of draws had one switch"
    ax.text(1, -.82 if fixed else -.33, note, color=GRAY, fontsize=7.5, ha="center", va="center")
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path("results"), help="CSV input directory")
    directory = parser.parse_args().dir
    output = directory / "figures"
    output.mkdir(parents=True, exist_ok=True)
    crossing = next(r for r in read(directory / "crossings.csv")
                    if (r["metric"], r["left"], r["right"]) == ("tools_per_success", "bounded", "plain"))
    save(tradeoff(read(directory / "mixture.csv"), crossing), output / "timeout_tradeoff")
    formal = [r for r in read(directory / "by_fault.csv") if r["stage"] == "formal"]
    save(breakdown(formal), output / "fault_breakdown")
    save(sensitivity(read(directory / "sensitivity_crossings.csv")), output / "cost_sensitivity")
    print(f"Wrote three PDF and PNG figure pairs to {output}")


if __name__ == "__main__":
    main()
