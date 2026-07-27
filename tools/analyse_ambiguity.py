"""
Analyse the ambiguity among similar-name pairs in data/eval_pairs.tsv.

Reproduces the two analyses the Phase 0 findings lean on:

  A. Status cross-tab (finding 6): of similar-name pairs on DIFFERENT ABNs,
     what share are ACT/ACT vs ACT/CAN vs CAN/CAN, and how does that shift as
     the similarity threshold rises? ACT/CAN pairs collapse to one candidate
     under active-only search; CAN/CAN vanish; only ACT/ACT survive as genuine
     ambiguity.

  B. Entity-type breakdown (finding 5): the highest-scoring both-active pairs,
     tagged with entity type and name type, to separate business groups
     (mixed entity types -- company + sole trader, trust + trustee) from
     homonyms (same entity type).

Uses the SAME normalisation as measure_jaccard.py -- import it so the two
scripts cannot drift. STOP must NOT contain TRUST/TRUSTEE/ATF (see the
methodology note in the findings doc).

Usage:  python tools/analyse_ambiguity.py
"""

import sys
from collections import Counter

# Reuse the scorer and normaliser so results match measure_jaccard.py exactly.
sys.path.insert(0, "tools")
from measure_jaccard import (  # noqa: E402
    norm_suffix, trigrams, jaccard, load,
    LABEL, NAME_A, NAME_B, TYPE_A, TYPE_B,
    ENTITY_A, ENTITY_B, STATUS_A, STATUS_B,
)


def score(r):
    return jaccard(trigrams(norm_suffix(r[NAME_A])),
                   trigrams(norm_suffix(r[NAME_B])))


def status_crosstab(negs):
    """A. How the ACT/ACT share moves as the threshold rises."""
    scored = [(score(r), r) for r in negs]
    print("=== status cross-tab of cross-ABN similar-name pairs ===")
    for lo in (0.0, 0.5, 0.8, 0.95):
        sub = [r for s, r in scored if s >= lo]
        c = Counter(tuple(sorted((r[STATUS_A], r[STATUS_B]))) for r in sub)
        n = len(sub) or 1
        cells = "  ".join(f"{a}/{b}={v / n:6.1%}"
                          for (a, b), v in sorted(c.items()))
        print(f"  score >= {lo:<4}  n={len(sub):>6,}   {cells}")


def entity_breakdown(negs, threshold=0.95):
    """B. Highest-scoring both-active pairs, tagged with entity/name type."""
    both_active = [(score(r), r) for r in negs
                   if r[STATUS_A] == r[STATUS_B] == "ACT"]
    both_active.sort(key=lambda x: -x[0])

    print(f"\n=== both-active pairs scoring >= {threshold} "
          f"(entity + name type) ===")
    mixed = same = 0
    for s, r in both_active:
        if s < threshold:
            break
        types = {r[ENTITY_A], r[ENTITY_B]}
        if len(types) > 1:
            mixed += 1
        else:
            same += 1
        print(f"  {s:.3f}  {r[ENTITY_A]:<4} {r[TYPE_A]:<4} "
              f"{r[NAME_A][:32]:<32} | {r[ENTITY_B]:<4} {r[TYPE_B]:<4} "
              f"{r[NAME_B][:32]}")

    total = mixed + same or 1
    print(f"\n  mixed entity types (business groups): {mixed} "
          f"({mixed / total:.0%})")
    print(f"  same entity type (homonyms/variants): {same} "
          f"({same / total:.0%})")


def main():
    negs = [r for r in load() if r[LABEL] == "0"]
    print(f"{len(negs):,} cross-ABN (labelled-negative) pairs\n")
    status_crosstab(negs)
    entity_breakdown(negs)


if __name__ == "__main__":
    main()