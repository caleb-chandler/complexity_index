"""
Figures for the patent groups (inventors, assignees, CPC groups), saved in figures/patents/:

1. <kind>_distributions.png
   Left: the probability distribution of each of the 6 group measures (Max, Sum, JA; unweighted
   and weighted). Each measure is divided by its mean so all six share one axis. Groups that
   score 0 (every member is a starting patent) can't go on a log axis, so they are left out
   and their share is given in the title.
   Right: Spearman rank correlation between every pair of measures, on the groups with at
   least 10 patents (in a group of 1 patent, Max = Sum = JA by definition, which would make
   the measures look alike). 1 = the two measures put the groups in the same order.

2. <kind>_attack.png
   Targeted attack on single groups. Take a random sample of groups with at least 10 patents.
   Each group loses its members one at a time, highest assembly index first (the unweighted
   index orders the unweighted measures, the weighted index orders the weighted ones), and its
   measures are recomputed from the members left and divided by their starting values.
   Patents leave the group, not the network, so every patent's own score and path stay as
   they are: a removed patent still counts toward JA if a remaining member is built on it.
   AUC (in the legends) = area under a group's curve, from 0 to 1, higher = the measure holds
   up longer under the attack (the 1 - x line has 0.5); the median across the sampled groups.
   The weighted panel's legend also gives the Spearman rank correlation between the groups'
   weighted and unweighted AUCs: 1 = weighting doesn't change which groups hold up best.

3. max_over_ja.png
   How much of a group's knowledge base its top patent covers: Max / JA. JA is the knowledge
   base the whole group needs (the union of its members' paths); Max is the part its top patent
   needs. 1 = the top patent's path is all of it; the floor is 1/N (since JA <= N * Max),
   reached when members share nothing and all score like the top one. So 1 - Max/JA is how much
   Max, as a lower bound on the knowledge base, falls short. Plotted against group size N for
   every group with at least 2 patents: shading = share of the panel's groups, thick line =
   median at each size, thin lines = 25th and 75th percentiles. Each panel also gives, for the
   groups with at least 10 patents, the median, the middle 50% and the share below 0.5.

Inputs:  results/patents/<kind>.csv (patent_assembly.py), plus the assembly edgelist and
         <kind>_groups.csv in data/real/patents
Run:     python scripts/patent_figures.py
"""
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from patent_assembly import DATA, GROUPS, ROOT, assembly, read_recipes

RESULTS = ROOT / "results" / "patents"
FIGS = ROOT / "figures" / "patents"
NAMES = {"inventors": "Inventors", "assignees": "Assignees", "cpc": "CPC main groups"}

MEASURES = ["Max", "Sum", "JA", "Weighted Max", "Weighted Sum", "Weighted JA"]
SHORT = ["Max", "Sum", "JA", "W Max", "W Sum", "W JA"]
MIN_N, N_GROUPS, SEED = 10, 500, 0  # group size floor, groups sampled for the attack, seed
RHO_MIN = .8  # bottom of the rank-correlation color scale (all values are above it)

# colors: one hue per measure, solid = unweighted, dashed = weighted
COLOR = {"Max": "#257de0", "Sum": "#f47230", "JA": "#00b894"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT,
                     "xtick.color": TEXT2, "ytick.color": TEXT2, "text.color": TEXT,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": .6,
                     "legend.frameon": False, "figure.facecolor": "white"})


def line_style(measure):
    base = measure.removeprefix("Weighted ")
    return dict(color=COLOR[base], ls="--" if measure != base else "-", lw=2)


# ---------- figure 1: distributions + rank correlations ----------
def log_pdf(x, edges):
    """Probability density of x in the given (log-spaced) bins: share of values / bin width."""
    h, _ = np.histogram(x, edges)
    keep = h > 0
    mid = np.sqrt(edges[1:] * edges[:-1])
    return mid[keep], (h / (len(x) * np.diff(edges)))[keep]


def distributions(kind, df):
    fig, (ax, hm) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1.35, 1]})

    pos = df[df["Max"] > 0]  # a group scores 0 on every measure or on none
    norm = {m: pos[m] / pos[m].mean() for m in MEASURES}
    lo = min(v.min() for v in norm.values())
    hi = max(v.max() for v in norm.values())
    edges = np.logspace(np.log10(lo), np.log10(hi) + 1e-9, 30)
    for m in MEASURES:
        x, y = log_pdf(norm[m], edges)
        ax.plot(x, y, marker="o", ms=3, label=m, **line_style(m))
    ax.set(xscale="log", yscale="log", xlabel="score / mean score",
           ylabel="probability density",
           title=f"Distributions ({len(pos):,} groups; {1 - len(pos) / len(df):.0%} score 0 "
                 f"and are left out)")
    ax.legend(ncol=2, loc="lower left")

    big = df[df["N"] >= MIN_N]
    rho = big[MEASURES].corr(method="spearman").to_numpy()
    im = hm.imshow(rho, cmap="Blues", vmin=RHO_MIN, vmax=1)  # same scale in every figure
    for i in range(6):
        for j in range(6):
            hm.text(j, i, f"{rho[i, j]:.2f}", ha="center", va="center", fontsize=9,
                    color="white" if rho[i, j] > RHO_MIN + .6 * (1 - RHO_MIN) else TEXT)
    hm.set(xticks=range(6), yticks=range(6), xticklabels=SHORT, yticklabels=SHORT,
           title=f"Spearman rank correlation\n({len(big):,} groups with ≥ {MIN_N} patents)")
    hm.grid(False)
    hm.tick_params(length=0)
    for s in hm.spines.values():
        s.set_visible(False)
    fig.colorbar(im, ax=hm, fraction=.046, pad=.03).outline.set_visible(False)

    fig.suptitle(f"{NAMES[kind]}: the 6 group measures (10% patent sample)", x=.01, ha="left",
                 fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(FIGS / f"{kind}_distributions.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return pd.DataFrame(rho, index=SHORT, columns=SHORT)


# ---------- figure 2: targeted attack on single groups ----------
def attack(members, path, score, weight):
    """Max, Sum and JA of a group after removing 0, 1, ..., N members (highest score first).
    weight(new patents) = how much they add to JA (their number, or the sum of their costs)."""
    order = sorted(members, key=lambda t: (-score[t], t))
    s = np.array([score[t] for t in order] + [0], dtype=float)
    mx = s.copy()                       # sorted high to low: after removing r, the max is s[r]
    sm = np.cumsum(s[::-1])[::-1]       # sum of s[r:]
    # JA: put the members back lowest score first, keeping a running union of their paths
    ja = np.zeros(len(order) + 1)
    seen, total = set(), 0
    for r in range(len(order) - 1, -1, -1):
        new = path[order[r]] - seen
        seen |= new
        total += weight(new)
        ja[r] = total
    return mx, sm, ja


def attack_figure(kind, members, path, cost, unw, w, df):
    eligible = sorted(g for g, ts in members.items() if len(ts) >= MIN_N and max(unw[t] for t in ts) > 0)
    rng = np.random.default_rng(SEED)
    picked = rng.choice(eligible, min(N_GROUPS, len(eligible)), replace=False)
    grid = np.linspace(0, 1, 101)
    curves = {m: [] for m in MEASURES}
    ja_check = df.set_index("Group Name")
    for g in picked:
        ts, n = members[g], len(members[g])
        removed = np.arange(n + 1) / n  # x after each removal; straight lines in between
        for prefix, score, weight in [("", unw, len), ("Weighted ", w, lambda p: sum(cost[x] for x in p))]:
            mx, sm, ja = attack(ts, path, score, weight)
            assert ja[0] == ja_check.at[g, prefix + "JA"], f"{g}: JA does not match {kind}.csv"
            for m, c in zip(["Max", "Sum", "JA"], [mx, sm, ja]):
                curves[prefix + m].append(np.interp(grid, removed, c / c[0]))

    # area under each group's curve (0-1, higher = holds up longer)
    group_auc = {m: pd.Series(np.trapezoid(np.array(curves[m]), grid, axis=1)) for m in MEASURES}
    auc = {m: float(a.median()) for m, a in group_auc.items()}
    # does weighting change which groups hold up best? rank correlation of the groups' AUCs
    rho = {b: group_auc[b].corr(group_auc["Weighted " + b], method="spearman")
           for b in ["Max", "Sum", "JA"]}

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    for ax, prefix, title in zip(axes, ["", "Weighted "], ["Unweighted", "Weighted"]):
        ax.plot(grid, 1 - grid, color=TEXT2, ls=":", lw=1.2,
                label="1 − x (Sum if all scores were equal; AUC 0.50)")
        for base in ["Max", "Sum", "JA"]:
            m = prefix + base
            c = np.array(curves[m])
            q1, med, q3 = np.percentile(c, [25, 50, 75], axis=0)
            st = line_style(m)
            ax.fill_between(grid, q1, q3, color=st["color"], alpha=.15, lw=0)
            label = f"{m}   (AUC {auc[m]:.2f}" + (f"; ρ of AUCs with {base}: {rho[base]:.2f})" if prefix else ")")
            ax.plot(grid, med, label=label, **st)
        ax.set(title=title, xlabel="share of the group's patents removed (highest score first)",
               xlim=(0, 1), ylim=(0, 1.02))
        ax.legend(loc="upper right")
    axes[0].set_ylabel("measure / its starting value")
    fig.suptitle(f"{NAMES[kind]}: targeted attack on {len(picked)} random groups with ≥ {MIN_N} "
                 f"patents (of {len(eligible):,}); line = median, band = middle 50%",
                 x=.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(FIGS / f"{kind}_attack.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return len(picked), len(eligible), rho, auc


# ---------- figure 3: how much of a toolkit's knowledge base its top patent covers ----------
def max_ja_figure(dfs):
    """Max / JA against group size, for every group with at least 2 patents."""
    fig, axes = plt.subplots(2, 3, figsize=(15, 9), sharex="col", sharey=True)
    norm = matplotlib.colors.LogNorm(1e-5, 1)
    summary = {}
    for col, (kind, df) in enumerate(dfs.items()):
        d = df[(df["N"] >= 2) & (df["JA"] > 0)]
        n = d["N"].to_numpy()
        x = np.logspace(np.log10(2), np.log10(n.max()), 100)
        edges = np.unique(np.round(np.logspace(np.log10(2), np.log10(n.max() + 1), 20)))
        size_bin = np.digitize(n, edges)
        for row, prefix in enumerate(["", "Weighted "]):
            ax = axes[row, col]
            r = (d[prefix + "Max"] / d[prefix + "JA"]).to_numpy()
            # shade = share of this panel's groups in each hexagon (comparable across panels)
            hb = ax.hexbin(n, r, C=np.full(len(r), 1 / len(r)), reduce_C_function=np.sum,
                           xscale="log", gridsize=35, extent=(np.log10(2), np.log10(n.max()), 0, 1),
                           cmap="Blues", norm=norm, linewidths=0)
            ax.axhline(1, ls="--", color=TEXT2, lw=1,
                       label="Max / JA = 1: the top patent's path is the whole knowledge base")
            ax.plot(x, 1 / x, ls=":", color=TEXT2, lw=1.5,
                    label="Max / JA = 1 / N: the floor (members share nothing, all score like the top)")
            by_size = pd.Series(r).groupby(size_bin)
            q1, med, q3 = (by_size.quantile(q) for q in (.25, .5, .75))
            mid = pd.Series(n).groupby(size_bin).median()
            ok = by_size.size() >= 20
            ax.plot(mid[ok], med[ok], color=TEXT, lw=2, label="median at each group size")
            ax.plot(mid[ok], q1[ok], color=TEXT, lw=.9, label="25th and 75th percentiles")
            ax.plot(mid[ok], q3[ok], color=TEXT, lw=.9)
            big = n >= MIN_N
            lo, m, hi = np.percentile(r[big], [25, 50, 75])
            under_half = (r[big] < .5).mean()
            summary[NAMES[kind], prefix.strip() or "Unweighted"] = (lo, m, hi, under_half)
            ax.text(.97, .97, f"N ≥ {MIN_N}: median {m:.2f}\nmiddle 50% {lo:.2f}–{hi:.2f}\n"
                              f"below 0.5: {under_half:.0%}",
                    transform=ax.transAxes, va="top", ha="right", fontsize=9,
                    bbox=dict(facecolor="white", edgecolor="none", alpha=.85))
            ax.set_title(f"{NAMES[kind]}, {'weighted' if prefix else 'unweighted'}")
            ax.set_ylim(0, 1.03)
            ax.grid(False)
        axes[1, col].set_xlabel("group size N (patents in the sample)")
    for row in range(2):
        axes[row, 0].set_ylabel("Max / JA")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, bbox_to_anchor=(.45, -.03))
    cb = fig.colorbar(hb, ax=axes, fraction=.02, pad=.02)
    cb.set_label("share of the panel's groups")
    cb.outline.set_visible(False)
    fig.suptitle("How much of a group's knowledge base (JA) its top patent's path covers (Max): "
                 "Max / JA, groups with ≥ 2 patents", x=.01, ha="left", fontsize=13, fontweight="bold")
    fig.subplots_adjust(bottom=.15, hspace=.25, wspace=.08, right=.88)
    fig.savefig(FIGS / "max_over_ja.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return pd.DataFrame(summary, index=["25%", "median", "75%", "share < 0.5"]).T


if __name__ == "__main__":
    FIGS.mkdir(parents=True, exist_ok=True)
    path, cost = assembly(read_recipes(DATA / "assembly_edgelist.csv"))
    unw = {t: len(p) for t, p in path.items()}
    w = {t: sum(cost[x] for x in p) for t, p in path.items()}

    dfs = {}
    for kind in GROUPS:
        df = dfs[kind] = pd.read_csv(RESULTS / f"{kind}.csv", dtype={"Group Name": str, "Label": str},
                                     keep_default_na=False)
        mi = distributions(kind, df)
        print(f"\n{kind}: Spearman rank correlation, groups with >= {MIN_N} patents\n{mi.round(2)}")

        members = {}
        with open(DATA / f"{kind}_groups.csv", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["patent"] in path:
                    members.setdefault(r["group"], set()).add(r["patent"])
        n, of, rho, auc = attack_figure(kind, members, path, cost, unw, w, df)
        print(f"{kind}: attack on {n} of {of:,} groups with >= {MIN_N} patents; rank correlation of "
              f"group AUCs, weighted vs unweighted: " + ", ".join(f"{m} {v:.2f}" for m, v in rho.items()))
        print(f"{kind}: median AUC " + ", ".join(f"{m} {v:.2f}" for m, v in auc.items()))

    cover = max_ja_figure(dfs)
    print(f"\nMax / JA, groups with >= {MIN_N} patents\n{cover.round(2)}")
