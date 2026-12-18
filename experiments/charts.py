"""Result charts for the report (Phase 4, Member C).

Every number is read from the committed results files; nothing is typed in by hand. The only fixed values are the
operating point approved on 18 Dec (k = 10 for the analyst tier, epsilon = 1 for the researcher tier), used to mark
the chosen setting.

    linkage_risk.png              Fig. 3 (O1)      results/linkage_attack.csv
    query_error.png               Fig. 4 (O2)      results/utility_query_errors.csv
    privacy_utility_tradeoff.png  Fig. 5 (O1+O2)   results/linkage_attack.csv, results/utility_query_errors.csv
    performance.png               Fig. 6 (O3)      results/query_latency.csv, results/build_times.csv

Sizes are drawn for print: full page width 7.16 in, one column 3.5 in, 8 pt text, 300 dpi. Data sizes use one blue
from light to dark plus a marker shape each; approaches use the Fig. 1 colours (blue raw, grey masked, aqua
k-anonymity, orange DP), checked for colour-blind readers. Every line also has a text label.

Run from the repo root:
    .venv\\Scripts\\python.exe experiments\\charts.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")                                  # write files only, no window
import matplotlib.pyplot as plt                       # noqa: E402
import pandas as pd                                   # noqa: E402
from matplotlib.ticker import FuncFormatter           # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CHARTS = RESULTS / "charts"

CHOSEN_K = 10            # analyst tier (decision 18 Dec)
CHOSEN_EPSILON = 1.0     # researcher tier, total for the 12 queries (decision 18 Dec)

SIZES = ["10k", "40k", "full"]
SIZE_NAME = {"10k": "10,000", "40k": "40,000", "full": "71,515"}
SIZE_STYLE = {"10k": {"color": "#6aabf1", "marker": "o"},       # light blue
              "40k": {"color": "#2370cd", "marker": "s"},       # mid blue
              "full": {"color": "#0e3d7e", "marker": "^"}}      # dark blue
APPROACH_STYLE = {"raw": {"color": "#257de0", "marker": "o", "linestyle": "-"},
                  "masked": {"color": "#8c8c8c", "marker": "D", "linestyle": "--"},
                  "kanon": {"color": "#00b894", "marker": "s", "linestyle": "-"},
                  "dp": {"color": "#f47230", "marker": "^", "linestyle": "-"}}
APPROACH_NAME = {"raw": "raw", "masked": "masked", "kanon": f"k = {CHOSEN_K}", "dp": f"DP, ε = {CHOSEN_EPSILON:g}"}
TEXT, MUTED, BAND = "#191919", "#666666", "#f0f0f0"
FULL_WIDTH, COLUMN = 7.16, 3.5

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7.5, "figure.titlesize": 9,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED,
    "axes.grid": True, "grid.color": "#e5e5e5", "grid.linewidth": 0.6, "axes.axisbelow": True,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.labelcolor": TEXT, "text.color": TEXT,
    "lines.linewidth": 1.6, "lines.markersize": 4.5, "savefig.dpi": 300,
})


# ------------------------------------------------------------------ helpers
def label_lines(ax, items, dx=6, dy=0, min_gap_pt=9):
    """Direct labels beside line points, nudged apart so they never overlap.

    items: list of (x, y, text). Labels sit dx points to the right of (x, y); if two are closer than min_gap_pt
    vertically, the upper one moves up; dy lifts every label (points). Call after the axis limits are final.
    """
    fig = ax.figure
    fig.canvas.draw()                                   # runs the layout so the positions are final
    to_pixels = ax.transData.transform
    order = sorted(items, key=lambda it: to_pixels((it[0], it[1]))[1])
    gap = min_gap_pt * fig.dpi / 72
    placed = []
    for x, y, text in order:
        py = to_pixels((x, y))[1]
        target = max(py, placed[-1] + gap) if placed else py
        placed.append(target)
        ax.annotate(text, xy=(x, y), xytext=(dx, dy + (target - py) * 72 / fig.dpi), textcoords="offset points",
                    va="center", ha="left", fontsize=7.5, color=TEXT, annotation_clip=False)


def chosen_band(ax, x, text):
    """Light band behind the chosen setting, with a small note inside the top of the plot."""
    ax.axvspan(x - 0.3, x + 0.3, color=BAND, zorder=0)
    ax.annotate(text, xy=(x, 1), xycoords=("data", "axes fraction"), xytext=(0, -3), textcoords="offset points",
                ha="center", va="top", fontsize=7, color=MUTED)


def percent_ticks(ax):
    """Log-scale axis labels as plain numbers (0.1, 1, 10, 100)."""
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))


def save(fig, name):
    path = CHARTS / name
    fig.savefig(path, bbox_inches="tight", pad_inches=0.03, facecolor="white")
    plt.close(fig)
    print(f"Saved results/charts/{name}")


# ------------------------------------------------------------------ data from the results files
def linkage():
    df = pd.read_csv(RESULTS / "linkage_attack.csv")
    df["order"] = df["k"].rank(method="dense").astype(int) - 1          # masked (k = 1) first, then k2 ... k50
    return df.sort_values(["size", "order"])


def query_error():
    """Mean weighted relative error over the 12 queries, in %; DP also min and max over the 5 seeds."""
    df = pd.read_csv(RESULTS / "utility_query_errors.csv")
    kanon = (df[df["approach"] == "kanon"].groupby(["size", "k"])["weighted_rel_error"].mean() * 100).reset_index()
    per_seed = df[df["approach"] == "dp"].groupby(["size", "epsilon", "seed"])["weighted_rel_error"].mean() * 100
    dp = per_seed.groupby(["size", "epsilon"]).agg(["mean", "min", "max"]).reset_index()
    masked = df[df["approach"] == "masked"].groupby("size")["weighted_rel_error"].mean() * 100
    return kanon, dp, masked


# ------------------------------------------------------------------ Fig. 3: linkage risk (O1)
def fig_linkage(link):
    ticks = ["masked", "2", "5", "10", "25", "50"]
    fig, axes = plt.subplots(1, 2, figsize=(FULL_WIDTH, 2.5), layout="constrained")
    panels = [("expected_success_pct", "(a) Expected linkage success"),
              ("attribute_disclosure_pct", "(b) Attribute disclosure (readmission)")]
    for ax, (column, title) in zip(axes, panels):
        for size in SIZES:
            part = link[link["size"] == size]
            ax.plot(part["order"], part[column], **SIZE_STYLE[size], label=f"{SIZE_NAME[size]} patients")
        ax.set_xticks(range(len(ticks)), ticks)
        ax.set_xlim(-0.4, len(ticks) - 0.4)
        ax.set_ylim(0, link[column].max() * 1.12)
        ax.set_xlabel("Release: masked, then k-anonymity with k =")
        ax.set_ylabel("Targets (%)")
        ax.set_title(title, loc="left")
        chosen_band(ax, ticks.index(str(CHOSEN_K)), "chosen k")
        first = link[link["order"] == 0]
        label_lines(ax, [(0, row[column], SIZE_NAME[row["size"]]) for _, row in first.iterrows()], dy=5)
    fig.suptitle("Linkage attack on 1,000 targets: risk by release and data size")
    save(fig, "linkage_risk.png")


# ------------------------------------------------------------------ Fig. 4: query error (O2)
def fig_error(kanon, dp):
    k_values = sorted(kanon["k"].unique())
    eps_values = sorted(dp["epsilon"].unique())
    fig, axes = plt.subplots(1, 2, figsize=(FULL_WIDTH, 2.6), layout="constrained", sharey=True)
    a, b = axes
    for size in SIZES:
        part = kanon[kanon["size"] == size].sort_values("k")
        a.plot(range(len(part)), part["weighted_rel_error"], **SIZE_STYLE[size], label=f"{SIZE_NAME[size]} patients")
        part = dp[dp["size"] == size].sort_values("epsilon")
        b.fill_between(range(len(part)), part["min"], part["max"], color=SIZE_STYLE[size]["color"], alpha=0.18,
                       linewidth=0)
        b.plot(range(len(part)), part["mean"], **SIZE_STYLE[size])
    a.set_xticks(range(len(k_values)), [f"{k:g}" for k in k_values])
    b.set_xticks(range(len(eps_values)), [f"{e:g}" for e in eps_values])
    a.set_xlabel("k (k-anonymity)")
    b.set_xlabel("ε (total privacy budget for the 12 queries)")
    a.set_ylabel("Weighted relative error (%), log scale")
    a.set_title("(a) k-anonymity: larger k, more error", loc="left")
    b.set_title("(b) Differential privacy: smaller ε, more error", loc="left")
    a.set_yscale("log")
    low = min(kanon["weighted_rel_error"].min(), dp["min"].min())
    high = max(kanon["weighted_rel_error"].max(), dp["max"].max())
    a.set_ylim(low / 1.6, high * 1.6)
    percent_ticks(a)
    for ax, n in ((a, len(k_values)), (b, len(eps_values))):
        ax.set_xlim(-0.4, n - 0.4)
    chosen_band(a, k_values.index(CHOSEN_K), "chosen k")
    chosen_band(b, eps_values.index(CHOSEN_EPSILON), "chosen ε")
    last_k = kanon[kanon["k"] == k_values[-1]]
    label_lines(a, [(len(k_values) - 1, r["weighted_rel_error"], SIZE_NAME[r["size"]]) for _, r in last_k.iterrows()])
    first_eps = dp[dp["epsilon"] == eps_values[0]]
    label_lines(b, [(0, r["mean"], SIZE_NAME[r["size"]]) for _, r in first_eps.iterrows()], dx=8, dy=6)
    fig.suptitle("Error of the 12 analysis queries against the raw answers (DP: mean and range over 5 seeds)")
    save(fig, "query_error.png")


# ------------------------------------------------------------------ Fig. 5: trade-off (O1 + O2)
def fig_tradeoff(link, kanon, masked):
    fig, ax = plt.subplots(figsize=(COLUMN, 2.8), layout="constrained")
    for size in SIZES:
        risk = link[link["size"] == size].set_index("k")["expected_success_pct"]
        error = kanon[kanon["size"] == size].set_index("k")["weighted_rel_error"]
        error.loc[1] = masked[size]                                     # masked release: k = 1 in linkage_attack.csv
        points = pd.DataFrame({"error": error, "risk": risk}).sort_index()
        ax.plot(points["error"], points["risk"], **SIZE_STYLE[size], label=f"{SIZE_NAME[size]} patients")
        chosen = points.loc[CHOSEN_K]
        ax.plot(chosen["error"], chosen["risk"], marker="o", markersize=10, markerfacecolor="none",
                markeredgecolor=TEXT, markeredgewidth=1, linestyle="none")
        if size == "10k":                                                # release names written once, on the top line
            ax.annotate("masked", (points["error"].iloc[0], points["risk"].iloc[0]), xytext=(5, 0),
                        textcoords="offset points", va="center", fontsize=7, color=MUTED)
            for k, row in points.iloc[1:].iterrows():
                ax.annotate(f"k={k:g}", (row["error"], row["risk"]), xytext=(3, 4), textcoords="offset points",
                            fontsize=7, color=MUTED)
    ax.plot([], [], marker="o", markersize=10, markerfacecolor="none", markeredgecolor=TEXT, linestyle="none",
            label=f"chosen k = {CHOSEN_K}")
    ax.legend(loc="upper right", frameon=False)
    ax.set_xlim(left=-0.6)
    ax.set_ylim(0, link["expected_success_pct"].max() * 1.12)
    ax.set_xlabel("Weighted query error (%)")
    ax.set_ylabel("Expected linkage success (%)")
    ax.set_title("Privacy risk against query error, k-anonymity")
    save(fig, "privacy_utility_tradeoff.png")


# ------------------------------------------------------------------ Fig. 6: performance (O3)
def fig_performance():
    lat = pd.read_csv(RESULTS / "query_latency.csv")
    lat = lat[(lat["approach"] != "kanon") | (lat["k"] == CHOSEN_K)]
    median = lat.groupby(["dbms", "approach", "size"])["median_ms"].median().reset_index()
    build = pd.read_csv(RESULTS / "build_times.csv")
    load = build[(build["approach"] == "raw") & (build["step"] == "load")]

    fig, axes = plt.subplots(1, 3, figsize=(FULL_WIDTH, 2.6), layout="constrained",
                             gridspec_kw={"width_ratios": [1, 1, 0.9]})
    top = median["median_ms"].max() * 1.12
    for ax, dbms, title in ((axes[0], "mongodb", "(a) MongoDB query latency"),
                            (axes[1], "mysql", "(b) MySQL query latency")):
        ends = []
        for approach in ["raw", "masked", "kanon", "dp"]:
            part = median[(median["dbms"] == dbms) & (median["approach"] == approach)].set_index("size").loc[SIZES]
            ax.plot(range(len(SIZES)), part["median_ms"], **APPROACH_STYLE[approach])
            ends.append((len(SIZES) - 1, part["median_ms"].iloc[-1], APPROACH_NAME[approach]))
        ax.set_xticks(range(len(SIZES)), [SIZE_NAME[s] for s in SIZES])
        ax.set_xlim(-0.3, len(SIZES) - 0.3)
        ax.set_ylim(0, top)
        ax.set_xlabel("Patients")
        ax.set_ylabel("Median query time (ms)")
        ax.set_title(title, loc="left")
        label_lines(ax, ends)

    ax = axes[2]
    width = 0.38
    for i, (dbms, name, face, hatch) in enumerate((("mongodb", "MongoDB", "#4d4d4d", ""),
                                                   ("mysql", "MySQL", "#bdbdbd", "///"))):
        part = load[load["dbms"] == dbms].set_index("size").loc[SIZES]
        xs = [j + (i - 0.5) * width for j in range(len(SIZES))]
        bars = ax.bar(xs, part["median_s"], width=width - 0.04, color=face, hatch=hatch, edgecolor="white",
                      linewidth=0.5, label=name)
        ax.bar_label(bars, labels=[f"{v:.1f}" for v in part["median_s"]], padding=1.5, fontsize=6.5, color=TEXT)
    ax.set_xticks(range(len(SIZES)), [SIZE_NAME[s] for s in SIZES])
    ax.set_ylim(0, load["median_s"].max() * 1.15)
    ax.set_xlabel("Patients")
    ax.set_ylabel("Load time, raw data (s)")
    ax.set_title("(c) Load time", loc="left")
    ax.legend(loc="upper left", frameon=False)
    ax.grid(axis="x", visible=False)
    fig.suptitle("Query latency (median of the 12 queries, own role login) and load time, MongoDB and MySQL")
    save(fig, "performance.png")


def main():
    CHARTS.mkdir(parents=True, exist_ok=True)
    link = linkage()
    kanon, dp, masked = query_error()
    fig_linkage(link)
    fig_error(kanon, dp)
    fig_tradeoff(link, kanon, masked)
    fig_performance()


if __name__ == "__main__":
    main()
