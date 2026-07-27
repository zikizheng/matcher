"""
Measure similarity distributions over data/eval_pairs.tsv.

Answers the Phase 0 questions:
  1. Does trigram Jaccard separate positives from negatives at all?
  2. How much does stripping legal suffixes (PTY/LTD/THE/TRUST) buy?
  3. Character trigrams or word tokens?
  4. What fraction of positives score too low for ANY band configuration to
     retrieve? That number decides whether a second blocking key (initials,
     phonetic) is worth building.

Usage:  python tools/measure_jaccard.py [threshold]
"""

import re
import sys
from collections import defaultdict

PAIRS = "data/eval_pairs.tsv"

# eval_pairs.tsv columns
(LABEL, NAME_A, NAME_B, TYPE_A, TYPE_B, ENTITY_A, ENTITY_B,
 ABN_A, ABN_B, STATUS_A, STATUS_B, NORM_IDENTICAL, PAIR_KIND) = range(13)

PUNCT = re.compile(r"[^A-Z0-9 ]+")

# Tokens carried by so many names that they cannot discriminate between
# entities. Conservative list -- worth re-tuning once you have IDF weights.
STOP = {
    "PTY", "LTD", "LIMITED", "PROPRIETARY", "INC", "INCORPORATED",
    "THE", "AND", "CO", "COMPANY",
}

K = 3  # shingle length


# ---------- normalisation variants ----------

def norm_case(s):
    """Case fold and collapse whitespace only."""
    return " ".join(s.upper().split())


def norm_punct(s):
    """Also strip punctuation. 'A.P. South' -> 'A P SOUTH'."""
    return " ".join(PUNCT.sub(" ", s.upper()).split())


def norm_suffix(s):
    """Also drop non-discriminative legal tokens."""
    toks = [t for t in norm_punct(s).split() if t not in STOP]
    return " ".join(toks) if toks else norm_punct(s)


NORMS = (("case", norm_case), ("punct", norm_punct), ("suffix", norm_suffix))


# ---------- scorers ----------

def trigrams(s):
    """Character shingles with spaces removed, so word order and spacing do
    not dominate. 'A P SOUTH' -> APSOUTH -> {APS, PSO, SOU, OUT, UTH}."""
    t = s.replace(" ", "")
    if len(t) < K:
        return {t} if t else set()
    return {t[i:i + K] for i in range(len(t) - K + 1)}


def tokens(s):
    return set(s.split())


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


SCORERS = (("trigram", trigrams), ("token", tokens))


# ---------- reporting helpers ----------

def load():
    with open(PAIRS, encoding="utf-8") as f:
        f.readline()
        rows = [l.rstrip("\n").split("\t") for l in f]
    return [r for r in rows if len(r) >= 13]


def summarise(scores):
    n = len(scores)
    if not n:
        return 0.0, 0.0
    return sum(scores) / n, sorted(scores)[n // 2]


def histogram(pos, neg, buckets=20):
    """Text histogram: where do the two populations sit and overlap?"""
    def bin_counts(scores):
        counts = [0] * buckets
        for s in scores:
            counts[min(int(s * buckets), buckets - 1)] += 1
        return counts

    p, n = bin_counts(pos), bin_counts(neg)
    width = max(max(p), max(n)) or 1
    print(f"  {'score':<12}{'positives':<26}{'negatives'}")
    for i in range(buckets):
        lo = i / buckets
        bar_p = "#" * int(28 * p[i] / width)
        bar_n = "#" * int(28 * n[i] / width)
        print(f"  {lo:>4.2f}-{lo + 1 / buckets:<6.2f}"
              f"{bar_p:<26}|{bar_n}")


def sweep(pos, neg):
    print(f"\n  {'thresh':>7}{'recall':>9}{'precision':>11}{'F1':>8}")
    for t in [x / 20 for x in range(2, 19)]:
        tp = sum(1 for s in pos if s >= t)
        fp = sum(1 for s in neg if s >= t)
        recall = tp / len(pos) if pos else 0
        prec = tp / (tp + fp) if tp + fp else 0
        f1 = 2 * prec * recall / (prec + recall) if prec + recall else 0
        print(f"  {t:>7.2f}{recall:>9.1%}{prec:>11.1%}{f1:>8.3f}")


def main():
    threshold = float(sys.argv[1]) if len(sys.argv) > 1 else 0.5
    rows = load()
    pos_rows = [r for r in rows if r[LABEL] == "1"]
    neg_rows = [r for r in rows if r[LABEL] == "0"]
    # Trivially identical positives are free marks -- report without them.
    real_pos = [r for r in pos_rows if r[NORM_IDENTICAL] == "0"]

    print(f"{len(pos_rows):,} positives ({len(pos_rows) - len(real_pos):,} "
          f"trivially identical, excluded below) + {len(neg_rows):,} negatives")

    # --- 1. which normalisation / scorer combination separates best? ---
    print(f"\n=== mean score by normalisation and scorer "
          f"(positives exclude trivial) ===")
    print(f"  {'norm':<8}{'scorer':<10}{'pos mean':>10}{'neg mean':>10}"
          f"{'gap':>8}{'pos < ' + str(threshold):>12}")

    best = None
    cache = {}
    for nname, nfn in NORMS:
        for sname, sfn in SCORERS:
            ps = [jaccard(sfn(nfn(r[NAME_A])), sfn(nfn(r[NAME_B])))
                  for r in real_pos]
            ns = [jaccard(sfn(nfn(r[NAME_A])), sfn(nfn(r[NAME_B])))
                  for r in neg_rows]
            cache[(nname, sname)] = (ps, ns)
            pmean, _ = summarise(ps)
            nmean, _ = summarise(ns)
            below = sum(1 for s in ps if s < threshold) / len(ps) if ps else 0
            gap = pmean - nmean
            print(f"  {nname:<8}{sname:<10}{pmean:>10.3f}{nmean:>10.3f}"
                  f"{gap:>8.3f}{below:>12.1%}")
            if best is None or gap > best[0]:
                best = (gap, nname, sname)

    _, bnorm, bscorer = best
    print(f"\n  widest separation: {bnorm} + {bscorer}")

    ps, ns = cache[(bnorm, bscorer)]

    # --- 2. distribution shape ---
    print(f"\n=== distribution: {bnorm} + {bscorer} ===")
    histogram(ps, ns)

    # --- 3. per-stratum: where is the difficulty? ---
    nfn = dict(NORMS)[bnorm]
    sfn = dict(SCORERS)[bscorer]

    by_stratum = defaultdict(list)
    for r in real_pos:
        by_stratum[r[ENTITY_A]].append(
            jaccard(sfn(nfn(r[NAME_A])), sfn(nfn(r[NAME_B]))))

    print(f"\n=== positives by stratum ({bnorm} + {bscorer}) ===")
    print(f"  {'stratum':<10}{'n':>7}{'mean':>8}{'median':>9}"
          f"{'< ' + str(threshold):>10}{'< 0.2':>8}")
    for stratum, scores in sorted(by_stratum.items(),
                                  key=lambda kv: -len(kv[1])):
        mean, median = summarise(scores)
        low = sum(1 for s in scores if s < threshold) / len(scores)
        vlow = sum(1 for s in scores if s < 0.2) / len(scores)
        print(f"  {stratum:<10}{len(scores):>7,}{mean:>8.3f}{median:>9.3f}"
              f"{low:>10.1%}{vlow:>8.1%}")

    # --- 4. threshold sweep ---
    print(f"\n=== threshold sweep ({bnorm} + {bscorer}) ===")
    sweep(ps, ns)

    # --- 5. the pairs to categorise by hand ---
    scored_pos = sorted(zip(ps, real_pos), key=lambda x: x[0])
    scored_neg = sorted(zip(ns, neg_rows), key=lambda x: -x[0])

    print("\n=== 20 lowest-scoring POSITIVES (why did these fail?) ===")
    for s, r in scored_pos[:20]:
        print(f"  {s:.3f} [{r[ENTITY_A]:<4}] {r[NAME_A][:42]:<42} | "
              f"{r[NAME_B][:42]}")

    print("\n=== 20 highest-scoring NEGATIVES (are any actually the same "
          "business?) ===")
    for s, r in scored_neg[:20]:
        print(f"  {s:.3f} {r[NAME_A][:42]:<42} | {r[NAME_B][:42]}")


if __name__ == "__main__":
    main()