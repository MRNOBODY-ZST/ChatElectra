"""Compare one JLCEDA 2.0.0 netlist with an unmodified, expanded-designator BOM export."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys

COLUMNS = ("Footprint", "Manufacturer Part", "Supplier Part")
RC_SIZE = r"(?:01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, "duplicate JSON key " + key)
        data[key] = value
    return data


def scalar(value):
    if value is None:
        return ""
    require(isinstance(value, str), "expected a string property")
    return value.strip()


def inventory(raw):
    doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(doc, dict) and doc.get("version") == "2.0.0", "expected JLCEDA 2.0.0")
    parts = doc.get("components")
    require(isinstance(parts, dict) and parts, "empty components")
    rows, excluded = {}, []
    for part in parts.values():
        require(isinstance(part, dict) and isinstance(part.get("props"), dict), "missing props")
        props = part["props"]
        ref = scalar(props.get("Designator"))
        require(ref and ref not in rows and ref not in excluded, "invalid or duplicate designator " + ref)
        flag = props.get("Add into BOM")
        require(flag in ("yes", "no"), "unknown Add into BOM for " + ref)
        if flag == "no":
            excluded.append(ref)
            continue
        row = {k: scalar(props.get(k)) for k in COLUMNS[1:] + ("Supplier Footprint",)}
        row["Footprint"] = scalar(props.get("FootprintName"))
        rows[ref] = row
    require(rows, "no BOM components")
    return rows, sorted(excluded)


def exported(raw):
    utf16 = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
    text = raw.decode("utf-16" if utf16 else "utf-8-sig")
    require(text.strip() and "\0" not in text, "empty or unsupported BOM encoding")
    sep = "\t" if "\t" in text.splitlines()[0] else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=sep, strict=True)
    header = reader.fieldnames
    require(header and len(set(header)) == len(header), "missing or duplicate BOM columns")
    require(set(COLUMNS + ("Quantity", "Designator")) <= set(header), "missing BOM columns")
    rows = {}
    for row in reader:
        require(None not in row and None not in row.values(), f"malformed BOM row {reader.line_num}")
        refs = [r.strip() for r in re.split(r"[,;，]", row["Designator"])]
        require(row["Quantity"].strip().isascii() and row["Quantity"].strip().isdigit()
                and int(row["Quantity"]) == len(refs), f"quantity mismatch on row {reader.line_num}")
        for ref in refs:
            require(ref and ref not in rows, "empty or duplicate BOM designator " + ref)
            rows[ref] = {key: scalar(row[key]) for key in COLUMNS}
    require(rows, "empty BOM")
    return rows


def compare(netlist, bom):
    expected, excluded = inventory(netlist)
    got = exported(bom)
    differences, flags, unknown, same = [], [], [], []
    for ref, item in sorted(expected.items()):
        if ref in got:
            for key in COLUMNS:
                if item[key] != got[ref][key]:
                    differences.append(dict(ref=ref, field=key, netlist=item[key], bom=got[ref][key]))
        # No size inference from MPN substrings, metric aliases, or library-specific suffixes.
        fp, supplier = item["Footprint"], item["Supplier Footprint"]
        if re.fullmatch(r"[RC][0-9]+", ref):
            if re.fullmatch(ref[0] + RC_SIZE, fp) and re.fullmatch(RC_SIZE, supplier):
                if fp[1:] == supplier:
                    same.append(ref)
                else:
                    flags.append(dict(ref=ref, footprint=fp, supplierFootprint=supplier))
            else:
                unknown.append(ref)
    missing = sorted(expected.keys() - got.keys())
    extra = sorted(got.keys() - expected.keys())
    absent = {key: sorted(r for r in expected if not expected[r][key]) for key in COLUMNS}
    issue = missing or extra or differences or flags
    return dict(status="review" if issue else "no-declared-difference",
                expected=len(expected), exported=len(got), excluded=excluded, missing=missing,
                extra=extra, fieldDifferences=differences, missingDeclarations=absent,
                rc=dict(differentSizeLabels=flags, equalSizeLabels=same, unverified=unknown),
                netlistSha256=hashlib.sha256(netlist).hexdigest(), bomSha256=hashlib.sha256(bom).hexdigest())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("netlist", type=Path)
    cli.add_argument("bom", type=Path)
    args = cli.parse_args()
    try:
        result = compare(args.netlist.read_bytes(), args.bom.read_bytes())
    except (OSError, ValueError, csv.Error) as exc:
        result = dict(status="incomplete", reason=str(exc))
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return {"no-declared-difference": 0, "review": 1, "incomplete": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
