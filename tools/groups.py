"""
Quantify the business-group pattern: how often does one normalised name map to
MORE THAN ONE active ABN?

This is the precision ceiling for name-only retrieval. If an invoice carries a
brand shared by a Pty Ltd, its owner as sole trader, and the family trust, no
string method can pick one -- and picking one would be the wrong output
anyway. The right output is the group, annotated.

NOTE on the stop list: PTY / LTD / LIMITED / PROPRIETARY only state legal
form and are safe to strip. TRUST / TRUSTEE / ATF are NOT -- they distinguish
structurally different entities, and stripping them manufactured false
collisions in an earlier run. They stay.

Usage:  python tools/groups.py
Memory: holds one dict entry per distinct active normalised name (~GBs).
"""

import re
import sys
from collections import Counter, defaultdict

NAMES = "./data/names.tsv"
ABN, NAME, NTYPE, ABN_STATUS, GST_STATUS, ENTITY, STATE, POSTCODE = range(8)

PUNCT = re.compile(r"[^A-Z0-9 ]+")
STOP = {"PTY", "LTD", "LIMITED", "PROPRIETARY", "INC", "INCORPORATED",
        "THE", "AND", "CO", "COMPANY"}


def normalise(name):
    toks = [t for t in PUNCT.sub(" ", name.upper()).split() if t not in STOP]
    return " ".join(toks)


def main():
    # normalised name -> {abn: (entity_type, gst_status)}
    index = defaultdict(dict)
    active_names = 0
    total = 0

    with open(NAMES, encoding="utf-8") as f:
        f.readline()
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 8:
                continue
            total += 1
            if p[ABN_STATUS] != "ACT":
                continue
            key = normalise(p[NAME])
            if len(key) < 3:
                continue
            active_names += 1
            index[key][p[ABN]] = (p[ENTITY], p[GST_STATUS])
            if total % 5_000_000 == 0:
                print(f"  {total:,} rows...", file=sys.stderr)

    print(f"\n{total:,} names, {active_names:,} on active ABNs")
    print(f"{len(index):,} distinct normalised active names")

    sizes = Counter(len(v) for v in index.values())
    multi = {k: v for k, v in index.items() if len(v) > 1}

    print(f"\n=== ABNs per normalised name ===")
    for n in sorted(sizes):
        if n > 8:
            break
        print(f"  {n:>3} ABN(s): {sizes[n]:>12,}  ({sizes[n]/len(index):6.2%})")
    tail = sum(c for n, c in sizes.items() if n > 8)
    print(f"  9+ ABNs:  {tail:>12,}")

    share = sum(c for n, c in sizes.items() if n > 1) / len(index)
    print(f"\nnames mapping to 2+ active ABNs: {len(multi):,} ({share:.2%})")

    # entity-type combinations, to confirm the structural patterns
    combos = Counter()
    gst_disagree = 0
    for abns in multi.values():
        combos[tuple(sorted({e for e, _g in abns.values()}))] += 1
        if len({g for _e, g in abns.values()}) > 1:
            gst_disagree += 1

    print(f"\n=== top entity-type combinations in multi-ABN names ===")
    for combo, c in combos.most_common(15):
        print(f"  {'+'.join(combo):<28} {c:>10,}")

    print(f"\ngroups whose members DISAGREE on GST status: "
          f"{gst_disagree:,} ({gst_disagree/len(multi):.1%})")
    print("  ^ these are the ones where picking the wrong ABN gives Docket "
          "the wrong GST answer")


if __name__ == "__main__":
    main()