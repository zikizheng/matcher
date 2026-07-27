"""
Inventory the ABR bulk extract: what tags, codes and shapes actually occur.

Run this BEFORE writing logic that branches on any status or type code, and
before sizing the eval set. One streaming pass over every file.

Usage:  python tools/inventory.py            # reads data/*.xml
        python tools/inventory.py data/x.xml # or one named file
"""

import glob
import sys
import xml.etree.ElementTree as ET
from collections import Counter

NAME_CONTAINERS = ("NonIndividualName", "IndividualName")


def inventory(paths):
    tags = Counter()               # every element tag seen inside <ABR>
    name_codes = Counter()         # (container tag, type attr)
    abn_status = Counter()
    gst_status = Counter()
    entity_types = Counter()
    replaced = Counter()
    names_per_record = Counter()   # how many names hang off one ABN
    # names-per-record split by entity type: sizes the free eval set
    names_by_entity = {}
    case_shape = Counter()         # upper / mixed / lower
    records = 0

    for path in paths:
        context = ET.iterparse(path, events=("start", "end"))
        _, root = next(context)

        for event, elem in context:
            if event != "end" or elem.tag != "ABR":
                continue

            records += 1
            replaced[elem.get("replaced", "<missing>")] += 1

            abn_el = elem.find("ABN")
            abn_status[abn_el.get("status", "<missing>") if abn_el is not None
                       else "<no ABN element>"] += 1

            gst_el = elem.find("GST")
            gst_status[gst_el.get("status", "<missing>") if gst_el is not None
                       else "<no GST element>"] += 1

            entity = elem.findtext("EntityType/EntityTypeInd") or "<missing>"
            entity_types[entity] += 1

            n_names = 0
            for node in elem.iter():
                tags[node.tag] += 1

                if node.tag not in NAME_CONTAINERS:
                    continue

                name_codes[(node.tag, node.get("type") or "<missing>")] += 1
                n_names += 1

                if node.tag == "NonIndividualName":
                    text = node.findtext("NonIndividualNameText") or ""
                else:
                    given = " ".join((g.text or "")
                                     for g in node.findall("GivenName"))
                    text = f"{given} {node.findtext('FamilyName') or ''}"

                text = " ".join(text.split())
                if text:
                    letters = [c for c in text if c.isalpha()]
                    if not letters:
                        case_shape["no letters"] += 1
                    elif all(c.isupper() for c in letters):
                        case_shape["all upper"] += 1
                    elif all(c.islower() for c in letters):
                        case_shape["all lower"] += 1
                    else:
                        case_shape["mixed"] += 1

            names_per_record[n_names] += 1
            names_by_entity.setdefault(entity, Counter())[n_names] += 1

            root.clear()

        print(f"  done {path}", file=sys.stderr)

    return dict(records=records, tags=tags, name_codes=name_codes,
                abn_status=abn_status, gst_status=gst_status,
                entity_types=entity_types, replaced=replaced,
                names_per_record=names_per_record,
                names_by_entity=names_by_entity, case_shape=case_shape)


def pairs(counter):
    """Positive pairs available from same-ABN names: sum of nC2."""
    return sum(n * (n - 1) // 2 * count for n, count in counter.items())


def show(title, counter, total=None):
    print(f"\n=== {title} ===")
    for key, count in counter.most_common():
        label = key if isinstance(key, str) else (
            " / ".join(map(str, key)) if isinstance(key, tuple) else str(key))
        pct = f"  ({count / total:6.2%})" if total else ""
        print(f"  {str(label):<28} {count:>12,}{pct}")


def main():
    paths = sys.argv[1:] or sorted(glob.glob("data/*.xml"))
    if not paths:
        sys.exit("no XML found in data/ -- unzip the extract there first")

    r = inventory(paths)
    total = r["records"]
    print(f"\nrecords: {total:,}")

    show("element tags inside <ABR>", r["tags"])
    show("name container / type code", r["name_codes"])
    show("ABN status", r["abn_status"], total)
    show("GST status", r["gst_status"], total)
    show("entity type", r["entity_types"], total)
    show('replaced attribute', r["replaced"], total)
    show("names per record", r["names_per_record"], total)
    show("name case", r["case_shape"])

    print("\n=== free positive pairs (same-ABN name pairs) ===")
    print(f"  {'TOTAL':<28} {pairs(r['names_per_record']):>12,}")
    for entity, counter in sorted(r["names_by_entity"].items(),
                                  key=lambda kv: -pairs(kv[1]))[:12]:
        multi = sum(c for n, c in counter.items() if n >= 2)
        print(f"  {entity:<28} {pairs(counter):>12,} pairs "
              f"from {multi:,} multi-name records")


if __name__ == "__main__":
    main()