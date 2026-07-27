"""
Build a labelled evaluation set of name pairs from data/names.tsv.

POSITIVES: two names sharing an ABN. Real variation recorded by real
businesses, not synthetic perturbation. Sampled ONE PAIR PER ABN and
stratified by entity type, because pair counts are quadratic in names per
record -- uniform sampling over the ~12.8M available pairs would be dominated
by a few hundred large corporates with dozens of trading names.

Within an ABN, pair the canonical name (LGL for individuals, MN for everyone
else: every record has exactly one) with an invoice-style name (TRD/BN/OTN).
That mirrors the real retrieval direction: an invoice carries a trading name,
the register holds the legal name. name_a is ALWAYS the register name and
name_b ALWAYS the invoice-style name.

NEGATIVES: names from DIFFERENT ABNs sharing a leading token of at least
MIN_TOKEN_LEN characters. Random cross-ABN pairs are trivially easy and would
flatter precision. The length floor matters: individual names abbreviate to
things like "A P SOUTH", and a bucket keyed on "A" is "names starting with A",
not "similar names".

CAVEAT ON NEGATIVE LABELS: some pairs will be the same real business
registered under two ABNs (restructures, trust arrangements). Those are
mislabelled and will understate precision.

Usage:  python tools/make_eval_set.py [seed]
Output: data/eval_pairs.tsv
"""

import random
import re
import sys
from collections import Counter, defaultdict

NAMES = "./data/names.tsv"
OUT = "./data/eval_pairs.tsv"

# Column order written by flatten.py
ABN, NAME, NTYPE, ABN_STATUS, GST_STATUS, ENTITY, STATE, POSTCODE = range(8)

# Strata: entity types with enough multi-name records to sample from.
# IND is the hard stratum (LGL <-> abbreviated TRD), PRV the easier one.
STRATA = ("IND", "PRV", "FPT", "DTT", "PTR")
TARGET_PER_STRATUM = 4000

CANONICAL = {"LGL", "MN"}                    # exactly one per record
INVOICE_STYLE = {"TRD", "BN", "OTN", "DGR"}  # what may appear on an invoice

MAX_NAMES_PER_TOKEN = 20   # caps negative-blocking memory
MIN_TOKEN_LEN = 3          # reject "A", "J" etc as blocking keys

PUNCT = re.compile(r"[^A-Z0-9 ]+")


def normalise(name):
    """Minimal fold: case, punctuation, whitespace. Used for BLOCKING and for
    the trivial-pair check only -- never for scoring. Scoring normalisation is
    a matching decision and belongs downstream where variants can be
    benchmarked against each other."""
    return " ".join(PUNCT.sub(" ", name.upper()).split())


def first_token(name):
    parts = normalise(name).split()
    return parts[0] if parts else ""


def abn_groups(path):
    """Yield (abn, [row, ...]) for ABNs with 2+ names. Rows for one ABN are
    contiguous because flatten.py writes all names of a record together."""
    with open(path, encoding="utf-8") as f:
        f.readline()  # header
        current, rows = None, []
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 8:
                continue
            if parts[ABN] != current:
                if len(rows) > 1:
                    yield current, rows
                current, rows = parts[ABN], []
            rows.append(parts)
        if len(rows) > 1:
            yield current, rows


def choose_pair(rows, rng):
    """(register_name_row, invoice_name_row, pair_kind)."""
    canon = [r for r in rows if r[NTYPE] in CANONICAL]
    invoice = [r for r in rows if r[NTYPE] in INVOICE_STYLE]
    if canon and invoice:
        return rng.choice(canon), rng.choice(invoice), "canon-invoice"
    if len(rows) >= 2:
        a, b = rng.sample(rows, 2)
        return a, b, "fallback"
    return None


def sample_positives(rng):
    """One reservoir-sampled pair per ABN, per stratum, in a single pass."""
    reservoir = {s: [] for s in STRATA}
    seen = Counter()

    for abn, rows in abn_groups(NAMES):
        entity = rows[0][ENTITY]
        if entity not in STRATA:
            continue
        chosen = choose_pair(rows, rng)
        if chosen is None:
            continue
        a, b, kind = chosen

        res = reservoir[entity]
        seen[entity] += 1
        if len(res) < TARGET_PER_STRATUM:
            res.append((abn, a, b, kind))
        else:
            j = rng.randrange(seen[entity])
            if j < TARGET_PER_STRATUM:
                res[j] = (abn, a, b, kind)

    for entity in STRATA:
        print(f"  {entity}: sampled {len(reservoir[entity]):,} "
              f"from {seen[entity]:,} eligible ABNs", file=sys.stderr)
    return reservoir


def sample_negatives(positives, rng, target):
    """Second pass: keep names whose leading token appears among the positive
    sample's tokens, reservoir-sampled within each bucket so the selection is
    not biased by file order (which tracks ABN ranges)."""
    tokens = set()
    for res in positives.values():
        for _abn, a, b, _kind in res:
            for name in (a[NAME], b[NAME]):
                tok = first_token(name)
                if len(tok) >= MIN_TOKEN_LEN:
                    tokens.add(tok)
    print(f"  blocking on {len(tokens):,} leading tokens "
          f"(min length {MIN_TOKEN_LEN})", file=sys.stderr)

    buckets = defaultdict(list)
    seen_tok = Counter()

    with open(NAMES, encoding="utf-8") as f:
        f.readline()
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 8:
                continue
            tok = first_token(parts[NAME])
            if tok not in tokens:
                continue
            bucket = buckets[tok]
            seen_tok[tok] += 1
            if len(bucket) < MAX_NAMES_PER_TOKEN:
                bucket.append(parts)
            else:
                j = rng.randrange(seen_tok[tok])
                if j < MAX_NAMES_PER_TOKEN:
                    bucket[j] = parts

    negatives = []
    keys = [k for k, v in buckets.items() if len({r[ABN] for r in v}) >= 2]
    rng.shuffle(keys)

    for tok in keys:
        if len(negatives) >= target:
            break
        rows = buckets[tok]
        for _ in range(8):
            a, b = rng.sample(rows, 2)
            if a[ABN] != b[ABN] and normalise(a[NAME]) != normalise(b[NAME]):
                negatives.append((a, b))
                break

    print(f"  built {len(negatives):,} hard negatives", file=sys.stderr)
    return negatives


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20260722
    rng = random.Random(seed)

    print("pass 1: positives", file=sys.stderr)
    positives = sample_positives(rng)
    n_pos = sum(len(v) for v in positives.values())

    print("pass 2: hard negatives", file=sys.stderr)
    negatives = sample_negatives(positives, rng, n_pos)

    trivial = 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as out:
        out.write("\t".join((
            "label", "name_a", "name_b", "type_a", "type_b",
            "entity_a", "entity_b", "abn_a", "abn_b",
            "status_a", "status_b", "norm_identical", "pair_kind",
        )) + "\n")

        for entity, res in positives.items():
            for _abn, a, b, kind in res:
                # Identical after normalisation: scores 1.0 on any metric and
                # carries no information. Kept but flagged, so recall can be
                # reported with and without.
                same = int(normalise(a[NAME]) == normalise(b[NAME]))
                trivial += same
                out.write("\t".join((
                    "1", a[NAME], b[NAME], a[NTYPE], b[NTYPE],
                    entity, entity, a[ABN], b[ABN],
                    a[ABN_STATUS], b[ABN_STATUS], str(same), kind,
                )) + "\n")

        for a, b in negatives:
            out.write("\t".join((
                "0", a[NAME], b[NAME], a[NTYPE], b[NTYPE],
                a[ENTITY], b[ENTITY], a[ABN], b[ABN],
                a[ABN_STATUS], b[ABN_STATUS], "0", "token-block",
            )) + "\n")

    print(f"\nwrote {OUT}: {n_pos:,} positives "
          f"({trivial:,} trivially identical after normalisation) "
          f"+ {len(negatives):,} negatives, seed {seed}", file=sys.stderr)


if __name__ == "__main__":
    main()