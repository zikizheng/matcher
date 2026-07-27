# Phase 0 — Corpus Characterisation and Task Definition

**Status:** in progress
**Extract:** ABN Bulk Extract, `20260722` (all 20 public parts), data.gov.au, CC-BY 3.0 AU
**Scope:** everything here is measurement on the register. No matcher exists yet.

---

## Why this phase exists

The point of Phase 0 was to answer three questions before writing any
matching code:

1. What is the task, precisely?
2. Is it solvable by string similarity, and for what fraction of the register?
3. What is the ceiling — where is the data itself ambiguous?

Two of the three answers contradicted the assumptions the project started
with. Both corrections were cheap here and would have been expensive after an
implementation existed.

---

## 1. The task, and two corrections

Matcher resolves supplier names to ABNs for [Docket](https://docket-checker.fly.dev/),
an invoice-checking tool built to automate the manual document checks in loan
assessment. What that means in practice took two attempts to get right.

### Original premise

Matcher began as a **performance** project. The plan was to replace Docket's
name-matching layer with a blocked, near-linear implementation and report the
speedup — the intended headline being a benchmark of the form *"full-corpus
matching reduced from tens of minutes to seconds by replacing a pairwise
Levenshtein scan with MinHash + LSH blocking."* Extending an existing tool
rather than starting fresh was deliberate: it supplies a v1 that was
measurably outgrown, which a greenfield project cannot.

**The premise was false.** Docket does not scan. It extracts an ABN from the
invoice, retrieves the single corresponding record from the ABR API, and runs
edit distance **once** to confirm the invoice's supplier name is close enough
to the registered name. One comparison against one record. There was no
O(n²) scan to eliminate, and the benchmark would have measured nothing.

What survived the correction is the case Docket *cannot* handle: no ABN
printed on the invoice, OCR extraction fails, or the extracted ABN does not
validate. With no key, the supplier has to be found in the register by name
alone — a search across millions of records, and a real scaling problem
rather than a manufactured one.

### Second framing

Link two names that refer to the same entity. **Also wrong**, and the eval
set proved it — see §4.

### Current definition

An invoice carries a supplier name and no usable ABN. Search the active
register and return the correct ABN, or report that nothing active matches —
itself a signal Docket should surface.

This is **retrieval**, not pairwise classification, and the distinction
determines how it must be evaluated (§9).

---

## 2. The corpus

The extract is a weekly snapshot, not a change history. One row per ABN
representing its current state; `replaced="N"` on all 20,384,062 records, and
no superseded versions are present. A name changed in 2018 shows only today's
value.

| | count |
|---|---|
| Records (ABNs) | 20,384,062 |
| Names after flattening | 27,928,877 |
| Names on **active** ABNs | 12,850,305 (46.0%) |
| Distinct normalised active names | 11,207,337 |

### ABN status

| status | count | share |
|---|---|---|
| `CAN` cancelled | 11,345,991 | 55.66% |
| `ACT` active | 9,038,071 | 44.34% |

**More than half the register is cancelled entities.** This is the single
most consequential fact for index design (see §6).

### Name types

| code | meaning | count |
|---|---|---|
| `LGL` | Legal name (individuals) | 11,073,527 |
| `MN` | Main name (non-individuals) | 9,310,535 |
| `TRD` | Trading name — **frozen since 2012** | 4,523,394 |
| `BN` | Business name (ASIC-registered) | 2,567,047 |
| `OTN` | Other name | 445,664 |
| `DGR` | Deductible gift recipient name | 8,764 |

`LGL` count equals the `IND` entity-type count exactly, and `MN` equals the
`MainEntity` count exactly. **Every record carries exactly one canonical
name** — `LGL` for individuals, `MN` for everything else — which makes
"the register's name for this entity" unambiguous.

Trading names are unregistered names predating the national Business Names
Register (28 May 2012). The ABR stopped collecting and updating them at that
point; they are retained for historical reference only. **4.5M names in this
corpus have not been maintained for fourteen years.**

### Entity types

| code | meaning | share |
|---|---|---|
| `IND` | Individual / sole trader | 54.32% |
| `PRV` | Australian private company | 19.77% |
| `SMF` | Self-managed super fund | 4.99% |
| `FPT` | Family partnership | 4.76% |
| `DIT` / `DTT` | Discretionary trusts | 7.34% |
| `PTR` | Other partnership | 3.18% |

Sole traders are the majority of the register and, as §4 shows, also the
hardest cases.

### Text characteristics

| | count | share |
|---|---|---|
| All uppercase | 21,903,008 | 78.4% |
| Mixed case | 5,797,270 | 20.8% |
| All lowercase | 227,626 | 0.8% |
| No alphabetic characters | 973 | — |

Case folding is mandatory. Flattening deliberately performs **no**
normalisation — normalisation is a matching decision and belongs downstream
where variants can be benchmarked against one another.

---

## 3. Finding: name-only retrieval is viable for ~96% of the register

Normalising active names (case fold, strip punctuation, drop legal-form
tokens `PTY`/`LTD`/`LIMITED`/`PROPRIETARY`/`INC`/`THE`/`AND`/`CO`) and
grouping:

| ABNs per normalised name | count | share |
|---|---|---|
| 1 | 10,737,906 | **95.81%** |
| 2 | 340,351 | 3.04% |
| 3 | 60,035 | 0.54% |
| 4+ | 69,045 | 0.61% |

**95.81% of active normalised names map to exactly one ABN.** Where a name
can be found at all, it usually identifies a unique entity.

An earlier estimate put collisions near 28%. That figure came from a sample
blocked on shared leading tokens, which selects hard for collisions — it
measured the sampling method, not the register.

---

## 4. Finding: same-ABN name pairs are two different populations

The register appears to offer free labelled training data: two names on one
ABN must denote the same entity. In practice those pairs split into two
groups with nothing in common.

| population | example | matchable by string similarity |
|---|---|---|
| **Variants** | `QBE INSURANCE (INTERNATIONAL) LTD` ↔ `... LIMITED` | yes — this is the task |
| **Aliases** | a sole trader's legal name ↔ their unrelated trading name | never, by any method |

Aliases pair a person with a business brand that shares no characters with
their name — an individual's legal name against a trading name like
`RIVERBEND TILING`. A matcher that linked them would be broken. (Real
examples are in the run output; individuals' names are kept out of this
document — see §12.)

Measured over 20,000 stratified same-ABN pairs, trigram Jaccard on
suffix-normalised names:

| stratum | n | mean | median | < 0.2 |
|---|---|---|---|---|
| `PRV` | 2,981 | 0.342 | 0.091 | 56.2% |
| `FPT` | 3,772 | 0.191 | 0.080 | 63.2% |
| `IND` | 3,555 | 0.153 | 0.028 | 67.8% |
| `DTT` | 3,904 | 0.150 | 0.000 | 75.8% |
| `PTR` | 3,883 | 0.127 | 0.000 | 76.4% |

Median similarity at or near zero across every stratum. **Roughly two thirds
of same-ABN pairs share no textual content**, and every normalisation and
scorer combination tried produced a *negative* separation between these
"positives" and the sampled negatives.

That result invalidates the eval set as built, not the approach. Same-ABN
pairs are usable only after filtering to the variant subset — structurally
(e.g. requiring a shared non-stopword token), never by the metric under test.

---

## 5. Finding: 4.19% of active names are ambiguous, in two distinct ways

469,431 normalised names map to more than one active ABN. Grouping by the
entity types involved separates two phenomena:

| single entity type — **homonyms** | count |
|---|---|
| `IND` | 192,140 |
| `SMF` | 44,441 |
| `PRV` | 24,038 |
| `DIT` / `DTT` / `FUT` | 20,173 |

| mixed entity types — **business groups** | count |
|---|---|
| `IND`+`PRV` | 71,820 |
| `DTT`+`PRV` | 18,208 |
| `FPT`+`PRV` | 5,953 |
| `PRV`+`PTR`, `FUT`+`PRV`, `DTT`+`IND`, `DIT`+`PRV` | 16,261 |

**Homonyms** are genuinely different businesses that share a name — several
unrelated sole traders called `JOHN SMITH`, many independently-chosen
`«SURNAME» FAMILY SUPER FUND`s. `SMF` at 44,441 is diagnostic: super funds do
not form corporate groups.

**Business groups** are one economic entity in several legal wrappers. Two
patterns dominate, in roughly equal number:

```
PRV MN  SARZANO CONSULTING PTY LTD   | IND BN  Sarzano Consulting
PRV MN  HYDROTECK SOLUTIONS PTY LTD  | IND TRD HYDROTECK SOLUTIONS
```
A person registers a brand as a sole trader, later incorporates under the same
name, and does not cancel the original ABN. Direction is consistent: company
holds `MN`, individual holds `BN`/`TRD`.

```
DTT MN  MICAN ENTERPRISES TRUST      | PRV MN  MICAN ENTERPRISES PTY LIMITED
DIT TRD Jarowal Trust                | PRV MN  JAROWAL PTY LTD
```
A trust and its corporate trustee.

Across the 30 highest-similarity both-active pairs inspected, entity types
differed in 24 (80%).

**The two require opposite responses.** Returning both members of a homonym
pair is a disambiguation failure. Returning both members of a business group
is correct — suppressing one would be the error.

### Why this matters beyond retrieval

**62.3% of multi-ABN groups have members that disagree on GST status.**
Docket's rules engine flags GST charged by non-registered suppliers. Picking
the wrong group member produces a confident wrong answer about a legitimate
supplier — the worst available failure mode, since a wrong answer delivered
with a score attached is trusted.

---

## 6. Finding: restricting to active ABNs removes ~72% of cross-ABN ambiguity

Among sampled similar-name pairs on different ABNs:

| status pair | count | share | under active-only search |
|---|---|---|---|
| `ACT`/`CAN` | 5,257 | 47.5% | collapses to one candidate |
| `CAN`/`CAN` | 2,664 | 24.1% | absent from the index |
| `ACT`/`ACT` | 3,143 | **28.4%** | survives |

The `ACT`/`CAN` plurality is the restructure pattern — sole trader
incorporates, original ABN cancelled, both names still in the register.

Conditioning on similarity, the surviving `ACT`/`ACT` share does **not** rise
(28.4% → 32.4% → 23.8% → 21.0% at thresholds 0.0/0.5/0.8/0.95), so
restructures dominate throughout rather than concentrating among the
confusable pairs.

### Design consequence

Active and cancelled records serve different purposes and should be searched
in tiers, not as peers:

| outcome | meaning for Docket |
|---|---|
| active ABN matches | supplier identified — validate GST, name, entity type |
| only cancelled ABNs match | **flag**: supplier not currently registered |
| nothing matches | **flag**: not in the register under this name |

Implemented as one index partitioned by status, not two indexes — search
order is a query-time policy. Active-only also reduces the index to 12.85M
names (46%), which materially affects memory and build time.

**Caveat.** "No active match" will not always indicate irregularity. Trading
names froze in 2012, so a business trading under a brand first used after that
date and never registered as a business name has no register entry for that
brand at all. The flag likely needs conditioning (no active match **and** GST
charged, or **and** no ABN extracted) to keep the false-flag rate low enough
that reviewers continue to trust it.

---

## 7. Finding: the irreducible cases

```
PRV TRD  MACDON PTY LIMITED  |  DTT TRD  MACDON PTY LTD
```

Two active ABNs, two trading names, differing only by suffix abbreviation.
No string method resolves this, because a human reading only the names could
not either. Ambiguity irreducible in principle is a property of the register;
reporting it is a result, not a failure.

The correct output for such cases is the annotated group — *"matched 2 related
ABNs: Pty Ltd (GST registered), discretionary trust (not GST registered)"* —
rather than a confident single pick.

---

## 8. Use cases: what consumes the matcher

The matcher's interface is fixed and narrow: a name goes in, a ranked list of
candidate ABNs comes out, each carrying its real digits, entity type, ABN
status, GST status, state and postcode. Everything below is a Docket-side
policy layer that consumes that output. None of it changes matcher scope — it
is recorded here because the findings above are what make each case
answerable, and because together they define why the index is worth building.

Docket receives an invoice with three possible ABN conditions. The matcher
serves all three.

### 8.1 ABN missing — recover it

No ABN on the invoice, or OCR failed to read one. Search by name, return the
best-matching active ABN, or report no confident match and route to human
review.

This is the base case, and its failure is cheap: "unsure, please check" costs
one manual review, which is the current process anyway. The output is a
suggestion, not an assertion, so the confidence bar is low.

### 8.2 ABN present but contradicts the name — flag possible misdirection

The invoice carries an ABN that validates, but the supplier **name** resolves
to a *different* active ABN. This is a distinct check from 8.1 and a more
valuable one.

The reason it matters is the error distribution. An honest invoice with a
mistyped ABN generally resolves to **nothing** — random digit errors do not
tend to land on another real, active entity whose name also matches. An
invoice whose name matches ABN *B* while the printed ABN is *A* is a specific,
non-random pattern. For a lender releasing funds against the invoice, the
concerning reading is that a legitimate supplier's details have been paired
with a different ABN so that payment routes elsewhere.

But it is not automatically a flag, and §5 is what lets Docket tell the cases
apart:

| name → ABN vs printed ABN | signal |
|---|---|
| same ABN | clean |
| different ABN, **same business group** (related entity types, shared locality) | note, low concern |
| different ABN, **unrelated entity** (different name, different state) | **red flag** |

The middle row is the business-group structure from §5 — a company invoicing
under its trust's ABN, or the reverse. The state/postcode signal (still open,
§10) is load-bearing here: it is what separates a related billing entity from
an unrelated one.

Two constraints keep the false-flag rate survivable, because a reviewer who is
burned by a wrong flag twice stops trusting it:

- **This is a positive claim, not the absence of one.** Telling a reviewer a
  name "belongs to a different ABN" manufactures suspicion about a real
  supplier if the match is wrong. The flag should fire only on a
  high-similarity match to a clearly unrelated active entity, never on a
  marginal one.
- **Frozen trading names (§2) cut against this.** A 2012-era trading name
  coincidentally matching some unrelated modern entity could raise a spurious
  flag. Restricting to active names and requiring entity-relatedness contains
  that.

### 8.3 ABN present but checksum-broken — reconstruct it, name-first

OCR produced an ABN that fails the checksum. The ABN is definitely corrupt;
the question is which ABN was meant.

The naive approach — enumerate OCR-plausible digit variants of the broken
string, keep those that pass the checksum, look them up — fails. Real OCR
errors on faint print come in twos and threes, so the variant space explodes;
and the ABN checksum is weak (a mod-89 weighted check, so ~1 in 89 random
11-digit strings passes), which means many variants pass while pointing at
unrelated entities or nothing. This converts one wrong ABN into several
plausible wrong ABNs.

Invert it. The **name** is the high-information signal; the corrupted ABN is a
weak secondary one, best used to disambiguate rather than to generate:

1. Name → matcher → ranked candidate ABNs (the 8.1 pipeline, unchanged).
2. For each candidate, compute a distance between its real ABN and the OCR'd
   string under an **OCR-aware cost model** — a weighted edit distance where
   confusable substitutions cost less (`8↔3`, `0↔O↔D`, `1↔7↔l`, `5↔S`, `6↔G`,
   `2↔Z`).
3. Rank by name similarity and ABN proximity combined.

The corrupted ABN now breaks ties among name candidates — exactly what is
needed when the name alone returns a business group or a near-homonym — and
the combinatorial enumeration never happens.

The cost model is a modelling opportunity, not a guess. Docket's OCR is AWS
Textract, whose digit misreads are characterisable; a log of past extractions
yields an empirical confusion matrix to weight the edit costs, rather than an
assumed one.

As in 8.2, reconstruction is a positive claim and must surface as a suggestion
with its evidence exposed — *"OCR likely misread the ABN; best reconstruction
is X (name match 0.94, 2 OCR-plausible substitutions)"* — never a silent
auto-correct. A human confirms; the tool does the expensive search and shows
its working.

### Why this matters for the project

One retrieval index answers three questions a loan assessor actually has:
recover a missing ABN, flag a present one that contradicts the supplier name,
and reconstruct a checksum-broken one name-first. The matcher's scope is
unchanged across all three — each is a thin policy layer over the same ranked
output — which is why they cost nothing in the build phase while substantially
widening what the finished tool does.

---

## 9. Methodology notes

**Pair counts are quadratic in names per record.** An ABN with *n* names
yields *n(n−1)/2* pairs, so one 605-name record contributes 182,710 pairs —
1.4% of the 12.8M total. Uniform sampling over pairs would have produced an
eval set dominated by a few hundred large corporates whose variants are
trivially easy. **Sampling is therefore one pair per ABN**, reservoir-sampled
in a single streaming pass, stratified by entity type.

**Strata are balanced for measurement, not representative of the
population.** 4,000 per stratum across `IND`/`PRV`/`FPT`/`DTT`/`PTR`, which
covers 5,497,545 of 6,085,617 multi-name ABNs (90.3%); super funds, public
companies and other trusts are unrepresented. Any single headline figure must
be weighted by the real distribution — `IND` is 61.7% of eligible ABNs *and*
the hardest stratum, so an unweighted average would flatter results
substantially.

**Trivially identical pairs are flagged, not dropped.** 1,905 of 20,000
positives (9.5%) are identical after normalisation and score 1.0 on any
metric. Dropping them would misrepresent the distribution; including them
silently would inflate recall. They carry a `norm_identical` column so
results can be reported both ways.

**Label noise in negatives is material.** Negatives were sampled by shared
leading token across differing ABNs. §5 shows a substantial fraction are the
same business under two ABNs — mislabelled, and understating precision. This
is the primary reason the eval set requires a three-class scheme (same ABN /
same group / unrelated) rather than a binary one.

**Normalisation.** `TRUST`, `TRUSTEE` and `ATF` were initially included in the
stop list and had to be removed: unlike `PTY`/`LTD`, they distinguish
structurally different entities, and stripping them manufactured false
collisions (`MICAN ENTERPRISES TRUST` ≡ `MICAN ENTERPRISES PTY LIMITED`).
This motivates asymmetric normalisation — strip suffixes at the blocking
stage where recall is the only goal, retain them at verification where
distinguishing a company from its trust is the job.

**Reproducibility.** Eval set seed `20260722`. The extract is a weekly
snapshot; all figures here are specific to the `20260722` release.

---

## 10. Open questions

- **State and postcode as a group classifier.** Prediction: homonyms scatter
  geographically while business-group members share an address. If it holds,
  state agreement cheaply distinguishes "return one candidate" from "return
  the annotated group".
- **Rebuild the eval set around retrieval.** Queries = register names
  perturbed as invoices corrupt them (OCR confusions, dropped suffixes,
  abbreviation, truncation); truth = source ABN; labels three-class.
- **Re-run similarity measurement** against a correct eval set. The §4 figures
  characterise the register, not the method.
- **Variant/alias ratio**, measured structurally, per stratum.
- **Names by status × name type**, to size the active index precisely.

---

## 11. Reproduction

```
python tools/inventory.py          # schema, codes, counts
python tools/flatten.py            # XML -> data/names.tsv (8 cols)
python tools/make_eval_set.py      # stratified labelled pairs
python tools/measure_jaccard.py    # similarity distributions (§4)
python tools/groups.py             # multi-ABN name analysis (§3, §5)
python tools/analyse_ambiguity.py  # status cross-tab + entity breakdown (§5, §6)
```

Run in that order — each step consumes the previous step's output. Eval set
seed `20260722`. Data files are gitignored (see §12).

---

## 12. Data source and licence

Derived from the [ABN Bulk Extract](https://data.gov.au/data/dataset/abn-bulk-extract),
Australian Business Register, extract dated **2026-07-22** (all 20 public
parts). Licensed under
[CC BY 3.0 AU](https://creativecommons.org/licenses/by/3.0/au/).

The data has been transformed: XML flattened to TSV at one row per name, with
names normalised for analysis. The Australian Business Register has no
involvement in this project and does not endorse it.

**The extract is not committed to this repository.** The licence permits
redistribution, but there is no reason to host 20 million names that anyone
can download from the source — and the register includes the legal names of
sole traders, who are real individuals. Examples in this document use
companies or illustrative substitutes rather than individuals' names, and the
same applies to any demo fixtures.

All figures in this document are specific to the `20260722` release. The
extract is published weekly, so a measurement against "the ABR" is
meaningless without the release date attached.