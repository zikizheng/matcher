"""
Flatten the ABR bulk extract XML into a TSV of (abn, name, name_type, ...).

One row per NAME, not per ABN -- an ABN with a main name and two trading
names produces three rows. Deliberately does no normalisation: raw names
only.
"""

import glob
import sys
import xml.etree.ElementTree as ET

NAME_CONTAINERS = ("NonIndividualName", "IndividualName")

COLUMNS = (
    "abn", "name", "name_type", "abn_status",
    "gst_status", "entity_type", "state", "postcode",
)


def extract_names(record):
    """Yield (name, type_code) for every name attached to one <ABR> record.
    """
    for node in record.iter():
        if node.tag not in NAME_CONTAINERS:
            continue

        code = node.get("type") or "UNK"

        if node.tag == "NonIndividualName":
            text = node.findtext("NonIndividualNameText") or ""
        else:
            # Individuals (sole traders) arrive split across elements, and
            # there can be more than one GivenName.
            given = " ".join((g.text or "") for g in node.findall("GivenName"))
            family = node.findtext("FamilyName") or ""
            text = f"{given} {family}"

        # Collapse all whitespace: also removes any tab that would corrupt
        # the TSV, and any newline inside a name field.
        text = " ".join(text.split())

        if text:
            yield text, code


def flatten(path, out):
    context = ET.iterparse(path, events=("start", "end"))
    _, root = next(context)

    records = 0
    rows = 0

    for event, elem in context:
        if event != "end" or elem.tag != "ABR":
            continue

        abn_el = elem.find("ABN")
        if abn_el is None or not (abn_el.text or "").strip():
            root.clear()
            continue

        abn = abn_el.text.strip()
        abn_status = abn_el.get("status", "")

        gst_el = elem.find("GST")
        gst_status = gst_el.get("status", "") if gst_el is not None else ""

        entity_type = elem.findtext("EntityType/EntityTypeInd") or ""
        state = elem.findtext(".//AddressDetails/State") or ""
        postcode = elem.findtext(".//AddressDetails/Postcode") or ""

        for name, code in extract_names(elem):
            out.write("\t".join((
                abn, name, code, abn_status,
                gst_status, entity_type, state, postcode,
            )) + "\n")
            rows += 1

        records += 1

        root.clear()

    return records, rows


def main():
    paths = sorted(glob.glob("data/*.xml"))
    if not paths:
        sys.exit("no XML found in data/ -- unzip the extract there first")

    total_records = total_rows = 0

    with open("data/names.tsv", "w", encoding="utf-8", newline="\n") as out:
        out.write("\t".join(COLUMNS) + "\n")
        for path in paths:
            records, rows = flatten(path, out)
            total_records += records
            total_rows += rows
            print(f"{path}: {records:,} records -> {rows:,} names", file=sys.stderr)

    print(f"\ntotal: {total_records:,} records -> {total_rows:,} names",
          file=sys.stderr)


if __name__ == "__main__":
    main()