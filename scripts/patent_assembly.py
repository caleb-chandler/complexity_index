"""
Assembly index of every patent in the sampled citation network, and Max, Sum and joint
assembly (JA) of every inventor, assignee and CPC group, unweighted and weighted.

Stands in for computations.compute_assembly on the patent data, with the same definitions:
- A patent's path is the patent itself plus the paths of everything it is built from (its
  citations). Starting patents (no citations in the sample) have an empty path and score 0.
- Unweighted assembly index = number of patents in the path (shared history counted once).
- Weighted: each patent in the path costs its recipe's joins, max(distinct inputs - 1, 1);
  the score is the sum of these costs.
- Group: Max and Sum of its members' scores. JA is the same measure taken on the union of
  the members' paths, so history shared between members is counted once.

Differences from compute_assembly, needed for the patents:
- Every patent has exactly one recipe (all of its citations), so there is no choosing
  between recipes. The scores are exact rather than greedy upper bounds, and one pass in
  topological order (cited patents before the patents citing them) replaces the
  repeat-until-nothing-changes loop.
- Patent numbers are read as text (10000041 is not an integer), and an empty partner
  (a patent citing a single patent) is allowed.
- A patent can be in many groups (several inventors, several CPC groups).

Inputs:  data/real/patents/assembly_edgelist.csv (scrapers/build_patent_edgelist.py) and
         data/real/patents/{inventors,assignees,cpc}_groups.csv (scrapers/build_patent_groups.py)
Outputs: results/patents/patents.csv (one row per patent) and
         results/patents/{inventors,assignees,cpc}.csv (one row per group)

Run:  python scripts/patent_assembly.py
"""
import csv
from graphlib import TopologicalSorter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "real" / "patents"
OUT = ROOT / "results" / "patents"
GROUPS = ["inventors", "assignees", "cpc"]

csv.field_size_limit(2**31 - 1)  # partner lists can be long


def read_recipes(path):
    """{patent: frozenset of the patents it is built from}, from an assembly edgelist."""
    recipes = {}
    with open(path, encoding="utf-8", newline="") as f:
        for i, o, p in csv.reader(f):
            # (input, *partners), or just (input,) when the partner is empty
            combo = frozenset([i, *p.split("+")]) if p else frozenset([i])
            # every row of a patent must give the same recipe
            assert recipes.setdefault(o, combo) == combo, f"{o} has more than one recipe"
    return recipes


def assembly(recipes):
    """Return (path, cost): path[t] = frozenset of patents built on the way to t (t
    included), cost[t] = joins of t's recipe. Starting patents get an empty path and no cost."""
    path, cost = {}, {}
    # static_order lists every patent after all the patents it is built from
    for t in TopologicalSorter(recipes).static_order():
        if t in recipes:
            combo = recipes[t]
            path[t] = frozenset([t]).union(*(path[x] for x in combo))
            cost[t] = max(len(combo) - 1, 1)
        else:
            path[t] = frozenset()  # starting patent: nothing has to be built
    return path, cost


def weighted(p, cost):
    """Weighted score of a path: the sum of the join costs of every patent in it."""
    return sum(cost[x] for x in p)


def group_scores(groups_path, path, cost, unw, w):
    """One row per group: Max, Sum and JA of its members, unweighted and weighted."""
    members, labels = {}, {}
    with open(groups_path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["patent"] in path:
                members.setdefault(r["group"], set()).add(r["patent"])
                labels[r["group"]] = r["label"]
    rows = []
    for g in sorted(members):
        ts = members[g]
        # merge every member's path: shared patents counted once
        joint = frozenset().union(*(path[t] for t in ts))
        rows.append((g, labels[g], len(ts),
                     max(unw[t] for t in ts), sum(unw[t] for t in ts), len(joint),
                     max(w[t] for t in ts), sum(w[t] for t in ts), weighted(joint, cost)))
    return pd.DataFrame(rows, columns=["Group Name", "Label", "N", "Max", "Sum", "JA",
                                       "Weighted Max", "Weighted Sum", "Weighted JA"])


if __name__ == "__main__":
    recipes = read_recipes(DATA / "assembly_edgelist.csv")
    path, cost = assembly(recipes)
    unw = {t: len(p) for t, p in path.items()}
    w = {t: weighted(p, cost) for t, p in path.items()}

    OUT.mkdir(parents=True, exist_ok=True)
    patents = pd.DataFrame({"Tech": list(path),
                            "Assembly Index": [unw[t] for t in path],
                            "Weighted Assembly Index": [w[t] for t in path]})
    patents.to_csv(OUT / "patents.csv", index=False)
    print(f"patents: {len(patents):,} ({len(recipes):,} built, "
          f"{len(patents) - len(recipes):,} starting) -> patents.csv")

    for kind in GROUPS:
        df = group_scores(DATA / f"{kind}_groups.csv", path, cost, unw, w)
        df.to_csv(OUT / f"{kind}.csv", index=False)
        print(f"{kind}: {len(df):,} groups -> {kind}.csv")
