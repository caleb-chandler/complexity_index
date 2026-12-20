"""
Group memberships of the sampled patents (the patents in data/real/patents/assembly_edgelist.csv,
built by build_patent_edgelist.py), from the PatentsView bipartite networks next to it:

    inventors.xml.zst -> inventors_groups.csv  group = PatentsView inventor id,  label = first + last name
    assignees.xml.zst -> assignees_groups.csv  group = PatentsView assignee id,  label = assignee name
    cpc.xml.zst       -> cpc_groups.csv        group = CPC main group (e.g. H04L63/00), label = its subclass (H04L)

The file lists each patent's CPC subgroups (H04L63/0428); they are merged into their main
group, so a patent in several subgroups of one main group is in it once.

Each output has a header "patent,group,label" and one row per (patent, group) pair. A patent
can be in many groups (several inventors, several CPC groups, both "inventional" and
"additional" CPC groups are kept). Rerun this after resampling the edgelist.

Run:  python scripts/scrapers/build_patent_groups.py [inventors] [assignees] [cpc]   (default: all)
"""
import csv
import html
import sys

from build_patent_edgelist import (DATA_RE, NODE_RE, OUT as EDGELIST, PATENTS, edge_re,
                                   graphml_chunks, graphml_keys)

# readable label of a group node, from its attributes (by attribute name)
LABELS = {
    "inventors": lambda d: f"{d.get('first_name', '')} {d.get('last_name', '')}".strip(),
    "assignees": lambda d: d.get("assignee_name") or d.get("name_harmonized", ""),
    "cpc": lambda d: d.get("subclass", ""),
}
# group id from the node's name (default: the name itself)
GROUP_IDS = {"cpc": lambda name: name.split("/")[0] + "/00"}  # subgroup -> main group


def sampled_patents():
    """Patent numbers in the assembly edgelist (inputs and results)."""
    patents = set()
    with open(EDGELIST, encoding="utf-8", newline="") as f:
        for line in f:
            i, o, _ = line.split(",", 2)
            patents.update((i, o))
    return patents


def memberships(kind, sample):
    """Sorted rows (patent, group, label) for the patents in sample."""
    path = PATENTS / f"{kind}.xml.zst"
    attr = {k: name for (on, name), k in graphml_keys(path).items() if on == "node"}
    edge_pat = edge_re()
    group_id = GROUP_IDS.get(kind, lambda name: name)
    patent = {}  # node number -> patent number (sampled patents only)
    group = {}   # node number -> (group id, label)
    rows = set()
    for text in graphml_chunks(path):
        # the file lists all nodes before any edge
        for m in NODE_RE.finditer(text):
            d = {attr[k]: v for k, v in DATA_RE.findall(m.group(2))}
            if d.get("is_patent") == "1":
                if d["name"] in sample:
                    patent[int(m.group(1))] = d["name"]
            else:
                group[int(m.group(1))] = (group_id(html.unescape(d["name"])),
                                          html.unescape(LABELS[kind](d)))
        for s, t in edge_pat.findall(text):
            s, t = int(s), int(t)
            if s in group:  # undirected: put the patent first
                s, t = t, s
            if s in patent and t in group:
                rows.add((patent[s], *group[t]))
        print(f"\r{kind}: {len(group):,} groups, {len(rows):,} memberships", end="",
              file=sys.stderr, flush=True)
    print(file=sys.stderr)
    return sorted(rows)


if __name__ == "__main__":
    sample = sampled_patents()
    print(f"{len(sample):,} patents in {EDGELIST.name}")
    for kind in sys.argv[1:] or LABELS:
        rows = memberships(kind, sample)
        out = PATENTS / f"{kind}_groups.csv"
        with open(out, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["patent", "group", "label"])
            w.writerows(rows)
        print(f"{kind}: {len(rows):,} memberships of {len({r[0] for r in rows}):,} patents "
              f"in {len({r[1] for r in rows}):,} groups -> {out.name}")
