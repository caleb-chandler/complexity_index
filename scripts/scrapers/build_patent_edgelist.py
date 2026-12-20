"""
Build an assembly-space edgelist from a uniform random sample of the USPTO patent citation
network (data/real/patents/citations.xml.zst: PatentsView via DataForge, GraphML compressed
with zstd).

A patent is built from the patents it cites, so each citing patent is one recipe whose
inputs are all of its citations (a hyperjoin, as in Minecraft). As in
build_minecraft_recipes.py, the recipe "c1 + c2 + c3 -> p" becomes one edge per input,
labelled with every other input joined by '+':
    c1,p,c2+c3
    c2,p,c1+c3
    c3,p,c1+c2
A patent that cites a single patent gives "c1,p," (empty partner).

Why a sample: the full network (11.4M patents, 146M citations) written this way is ~470 GB,
and every patent granted after ~2010 has ~4.6M patents upstream of it, too many to score.
So we keep a uniform random sample of the patents (default 10%, seed 0) and only the
citations between two sampled patents. A sampled patent keeps only ~10% of its citations,
so the scores come out much smaller than they would on the full network.

Cleaning:
- Duplicate citations are dropped.
- So are citations of a patent granted on or after the citing patent's grant date (3,100 in
  the full network). Every edge then points forward in time, so there are no cycles. Patents
  granted before 1976 have no grant date and cite nothing; citations of them are kept.
- 4 malformed cited numbers containing '+' (e.g. "+4253515", each cited once) are dropped.
- All citation categories (applicant, examiner, ...) are kept. The category is blank for
  every patent granted before 2002, so dropping examiner citations would thin out only the
  newer patents.

Steps:
1. Parse: stream the 1.5 GB file once (~10 min) and cache what is needed in
   citations_parsed.npz next to it. Later runs reuse it; delete it to parse again.
2. Sample, clean and write data/real/patents/assembly_edgelist.csv (no header,
   "source,target,partner").

Run:   python scripts/scrapers/build_patent_edgelist.py [--frac 0.1] [--seed 0]
Then:  python scripts/scrapers/build_patent_groups.py   (groups of the sampled patents)
To read it with pandas, pass dtype=str and keep_default_na=False. Otherwise patent numbers
like 10000041 load as integers and an empty partner loads as NaN.
"""
import argparse
import io
import re
import sys
from pathlib import Path

import numpy as np
import zstandard  # pip install zstandard

PATENTS = Path(__file__).resolve().parents[2] / "data" / "real" / "patents"
SRC = PATENTS / "citations.xml.zst"
CACHE = PATENTS / "citations_parsed.npz"
OUT = PATENTS / "assembly_edgelist.csv"

# who added the citation (edge attribute "category"), stored as a small integer
CATEGORIES = ["", "cited by applicant", "cited by examiner", "cited by other",
              "cited by third party", "imported from a related application"]
CAT_CODE = {c: i for i, c in enumerate(CATEGORIES)}

# ---------- reading GraphML (shared with build_patent_groups.py) ----------
KEY_RE = re.compile(r'<key id="(key\d+)" for="(\w+)" attr.name="([^"]+)"')
NODE_RE = re.compile(r'<node id="n(\d+)">(.*?)</node>', re.S)
DATA_RE = re.compile(r'<data key="(key\d+)">([^<]*)</data>')


def edge_re(data_key=None):
    """Regex for an edge's source and target node numbers, plus (optional) the value of
    data_key when it is the edge's first <data> line ('' if the edge doesn't have it)."""
    data = rf'\s*(?:<data key="{data_key}">([^<]*)</data>)?' if data_key else ""
    return re.compile(rf'<edge id="e\d+" source="n(\d+)" target="n(\d+)">{data}')


def graphml_keys(path):
    """{(node/edge, attribute name): key id}, from the <key> lines at the top of the file."""
    with open(path, "rb") as fh:
        head = zstandard.ZstdDecompressor().stream_reader(fh).read(1 << 20)
    return {(kind, name): k for k, kind, name in KEY_RE.findall(head.decode("utf-8", "replace"))}


def graphml_chunks(path, size=1 << 26):
    """Yield the decompressed text in ~64 MB pieces, each cut just after a </node> or
    </edge>, so that no node or edge is split between two pieces."""
    with open(path, "rb") as fh:
        reader = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(fh),
                                  encoding="utf-8", errors="replace")
        tail = ""
        while chunk := reader.read(size):
            text = tail + chunk
            cut = max(text.rfind("</node>"), text.rfind("</edge>"))
            if cut == -1:  # no complete node or edge yet
                tail = text
                continue
            cut += len("</node>")  # same length as "</edge>"
            yield text[:cut]
            tail = text[cut:]
        yield tail


# ---------- step 1: parse ----------
def parse():
    """Return (names, grant, src, dst, cat) as numpy arrays.

    names[i], grant[i]: patent number and grant date (Unix time, -1 if unknown) of node i.
    src[j] cites dst[j] (node numbers); cat[j] is the CATEGORIES index of who added it.
    """
    keys = graphml_keys(SRC)
    name_key, grant_key = keys["node", "name"], keys["node", "grant_date"]
    edge_pat = edge_re(keys["edge", "category"])
    names, grant = {}, {}
    src, dst, cat = [], [], []
    for text in graphml_chunks(SRC):
        for m in NODE_RE.finditer(text):
            i = int(m.group(1))
            data = dict(DATA_RE.findall(m.group(2)))
            names[i] = data.get(name_key, "")
            grant[i] = int(data.get(grant_key, -1))
        edges = edge_pat.findall(text)
        if edges:
            s, d, c = zip(*edges)
            src.append(np.array(s, dtype=np.int32))
            dst.append(np.array(d, dtype=np.int32))
            cat.append(np.array([CAT_CODE[x] for x in c], dtype=np.int8))
        print(f"\r{len(names):,} nodes, {sum(map(len, src)):,} edges", end="",
              file=sys.stderr, flush=True)
    print(file=sys.stderr)

    n = max(names) + 1
    assert len(names) == n, "node ids are not n0..n(N-1)"
    name_arr = np.array([names[i] for i in range(n)])
    grant_arr = np.array([grant[i] for i in range(n)], dtype=np.int64)
    return (name_arr, grant_arr, np.concatenate(src), np.concatenate(dst),
            np.concatenate(cat))


def load():
    """Parse the XML once, then reuse the cache."""
    if not CACHE.exists():
        names, grant, src, dst, cat = parse()
        np.savez(CACHE, names=names, grant=grant, src=src, dst=dst, cat=cat)
    z = np.load(CACHE)
    return z["names"], z["grant"], z["src"], z["dst"], z["cat"]


# ---------- step 2: sample, clean, write ----------
def sample(names, grant, src, dst, frac, seed):
    """Sampled node numbers, and the cleaned citations between them as rows
    (citing, cited), sorted by citing patent."""
    n = len(names)
    nodes = np.random.default_rng(seed).choice(n, round(frac * n), replace=False)
    keep = np.zeros(n, dtype=bool)
    keep[nodes] = True
    # 4 malformed cited numbers such as "+4253515" would break the '+' partner split
    for bad in ",+#":
        keep &= np.char.find(names, bad) == -1
    # both ends sampled, and the cited patent granted strictly earlier (or before 1976)
    m = keep[src] & keep[dst] & ((grant[dst] == -1) | (grant[dst] < grant[src]))
    pairs = np.unique(np.stack([src[m], dst[m]], axis=1), axis=0)  # sorts and dedupes
    return nodes, pairs


def write(names, nodes, pairs, path):
    """Write the assembly edgelist (see module docstring); return the number of rows."""
    sampled = names[nodes]
    assert len(set(sampled)) == len(sampled), "patent numbers are not unique"

    citing, cited = pairs[:, 0], pairs[:, 1]
    starts = np.flatnonzero(np.r_[True, citing[1:] != citing[:-1]])  # first row per patent
    rows = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for p, inputs in zip(citing[starts], np.split(cited, starts[1:])):
            p, ins = str(names[p]), [str(names[c]) for c in inputs]
            for j, c in enumerate(ins):
                f.write(f"{c},{p},{'+'.join(ins[:j] + ins[j + 1:])}\n")
                rows += 1
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--frac", type=float, default=0.1, help="fraction of patents sampled")
    ap.add_argument("--seed", type=int, default=0, help="random seed of the sample")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    names, grant, src, dst, cat = load()
    nodes, pairs = sample(names, grant, src, dst, args.frac, args.seed)
    rows = write(names, nodes, pairs, args.out)
    in_net = len(np.unique(pairs))
    print(f"sampled {len(nodes):,} of {len(names):,} patents; {len(pairs):,} citations "
          f"between them; {in_net:,} patents in the network "
          f"({len(np.unique(pairs[:, 0])):,} citing); {rows:,} rows -> {args.out}")
