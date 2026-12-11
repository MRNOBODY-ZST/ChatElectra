"""Compare native PAD_NET payload fingerprints with explicitly enumerated KiCad pin assignments."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re


def payload_digest(net):
    # Native .epcb2 PAD_NET body observed in saved LCEDA PCB documents.
    # The normalized record header separately carries owner,
    # pin number and per-footprint pad ID. A different body stays unknown.
    data = {"partitionId": "", "padNet": net, "padLen": None, "propagationDelay": None, "attrsMap": {}}
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf8")).hexdigest()


def native_inventory(host):
    owners, nets, rows, seen_pads = set(), set(), [], set()
    for raw, digest in host["recordHashes"].items():
        header = json.loads(raw)
        kind, uid = header["type"], header["id"]
        if kind not in ("NET", "PAD_NET", "COMPONENT"):
            continue
        if set(header) != {"type", "id"} or not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("malformed native header or SHA-256")
        if kind == "COMPONENT":
            if not isinstance(uid, str) or not uid or uid in owners:
                raise ValueError("invalid native component inventory")
            owners.add(uid)
            continue
        ids = json.loads(uid)
        if not isinstance(ids, list) or not all(isinstance(v, str) and v for v in ids) or ids[0] != kind:
            raise ValueError("invalid native record identity")
        if kind == "NET":
            if len(ids) != 2 or ids[1] in nets:
                raise ValueError("invalid native NET identity")
            nets.add(ids[1])
        else:
            _, owner, number, pad = ids
            if (owner, pad) in seen_pads:
                raise ValueError("duplicate physical pad identity")
            seen_pads.add((owner, pad))
            rows.append((owner, number, pad, digest))
    if not rows or not nets or any(owner not in owners for owner, _, _, _ in rows):
        raise ValueError("missing or inconsistent native NET, COMPONENT or PAD_NET inventory")
    return owners, nets, rows


def recover(host, pcb_parts, exported):
    """Return every observed physical pad, its exact digest match and independent owner candidates.

    Identity is based on physical count and pin number inventory. Net names
    enter only after a candidate owner has been chosen. Ambiguous components
    preserve every candidate, so swapping two identical footprints cannot pass.
    """
    result = {"status": "unknown", "rows": [], "owners": {}, "unknown": []}
    try:
        components, nets, observed = native_inventory(host)
        for ref, number in exported:
            if ref not in pcb_parts or not isinstance(number, str):
                raise ValueError("netlist component is absent from source PCB")
        for part in pcb_parts.values():
            numbers = part["padNumbers"]
            if (not isinstance(numbers, list) or type(part["physicalPads"]) is not int
                    or len(numbers) != part["physicalPads"] or any(not isinstance(n, str) or not n for n in numbers)):
                raise ValueError("invalid or incomplete numbered source footprint")
        names = nets | set(exported.values()) | {r["net"] for r in host["lines"] if r.get("net")}
        if any(not isinstance(n, str) or not n for n in names):
            raise ValueError("empty or non-text net name candidate")
        hashes = {payload_digest(n): n for n in names}
        if len(hashes) != len(names):
            raise ValueError("ambiguous native payload digest")
        by_owner = defaultdict(Counter)
        for uid, pin, _pad, _hash in observed:
            by_owner[uid][pin] += 1
        options = {}
        for uid, pins in sorted(by_owner.items()):
            candidates = []
            for ref, part in pcb_parts.items():
                # This frozen footprint inventory has no anonymous or unassigned
                # pads. If either occurs, the coverage tests below remain partial.
                if part["physicalPads"] == pins.total() and Counter(part["padNumbers"]) == pins:
                    candidates.append(ref)
            options[uid] = sorted(candidates)
        # A unique per-owner signature is not sufficient when two observed
        # components compete for the same reference or the inventory is incomplete.
        inventory_complete = (
            len(components) == len(pcb_parts) and len(options) == sum(p["physicalPads"] > 0 for p in pcb_parts.values())
            and len(observed) == sum(p["physicalPads"] for p in pcb_parts.values()))
        candidate_counts = Counter(ref for candidates in options.values() for ref in candidates)
        for uid, candidates in options.items():
            bound = inventory_complete and len(candidates) == 1 and candidate_counts[candidates[0]] == 1
            result["owners"][uid] = {"candidates": candidates, "reference": candidates[0] if bound else None}
        counts = Counter()
        target = []
        for uid, pin, pad, h in sorted(observed):
            name = hashes.get(h)
            ref = result["owners"][uid]["reference"]
            expected = exported.get((ref, pin)) if ref else None
            if name is None:
                status = "unrecognized-pad-payload"
            elif ref is None:
                status = "unverified-designator"
            elif expected is None:
                status = "missing-exported-pin"
            else:
                status = "match" if expected == name else "net-mismatch"
            row = {"componentId": uid, "padId": pad, "pin": pin, "nativeSha256": h, "nativeNet": name,
                   "reference": ref, "exportNet": expected, "status": status}
            result["rows"].append(row)
            counts[status] += 1
            if name == "LED":
                target.append(row)
        result.update(physicalPadRows=len(observed), sourcePhysicalPadCount=sum(p["physicalPads"] for p in pcb_parts.values()),
                      inventoryCountsMatch=inventory_complete, nativePadNetsDecoded=len(observed)-counts["unrecognized-pad-payload"],
                      uniquelyBoundOwners=sum(v["reference"] is not None for v in result["owners"].values()),
                      comparablePhysicalPads=counts["match"]+counts["net-mismatch"], counts=dict(sorted(counts.items())),
                      targetNativePads=target)
        result["status"] = ("mismatch" if counts["net-mismatch"] or counts["missing-exported-pin"] else
                            "verified" if inventory_complete and len(observed) == counts["match"] else "partial")
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        result["unknown"].append(str(error))
    return result
