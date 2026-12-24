"""Compare an attributed DDR4 layout report with SPRACU1A, table 2-7, DRS37."""
from decimal import Decimal
import re


def obj(fields):
    return {"type": "object", "properties": fields, "additionalProperties": False}


TEXT = {"type": "string"}
INTEGER = {"type": "integer"}
PIN = {"net": TEXT, "controllerBall": TEXT, "dramBall": TEXT}
SCHEMA = obj({
    "boardId": TEXT, "boardRevision": TEXT, "bomReport": TEXT, "pinMapReport": TEXT,
    "controller": obj({"ref": TEXT, "part": TEXT, "family": TEXT}),
    "memory": obj({"type": TEXT, "ranks": INTEGER, "devices": {"type": "array", "items":
        obj({"ref": TEXT, "part": TEXT, "widthBits": INTEGER})}}),
    "dataTopology": TEXT, "byte": INTEGER,
    "dqs": obj({"byte": INTEGER, "id": TEXT, "dramRef": TEXT, "plus": obj(PIN), "minus": obj(PIN)}),
    "dq": {"type": "array", "items": obj({**PIN, "bit": INTEGER, "dramRef": TEXT})},
    "timing": obj({"report": TEXT, "boardId": TEXT, "boardRevision": TEXT, "basis": TEXT, "referenceId": TEXT,
        "referenceDefinition": TEXT, "measurement": TEXT, "direction": TEXT, "unit": TEXT,
        "rows": {"type": "array", "items": obj({"net": TEXT, "dqsPair": TEXT, "referenceId": TEXT,
                                                 "sourceRow": TEXT, "skewPs": TEXT})}}),
})
DECIMAL = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
PART = {"am64x": r"AM64[124][12][A-Z0-9/\-]*", "am243x": r"AM243[124][A-Z0-9/\-]*"}


def known(value):
    return isinstance(value, str) and value.strip().casefold() not in {"", "unknown", "n/a", "tbd", "?", "未知"}


def floating_revision(value):
    return known(value) and value.strip().casefold() in {"latest", "current", "head", "最新", "当前"}


def record(value):
    return value if isinstance(value, dict) else {}


def records(value):
    return [record(v) for v in value] if isinstance(value, list) else []


def unexpected_fields(schema, data, path="observation"):
    if isinstance(data, dict) and schema.get("type") == "object":
        fields = schema["properties"]
        for key, value in data.items():
            child = path + "." + key
            if key not in fields:
                yield child
            else:
                yield from unexpected_fields(fields[key], value, child)
    elif isinstance(data, list) and schema.get("type") == "array":
        for i, value in enumerate(data):
            yield from unexpected_fields(schema["items"], value, f"{path}[{i}]")


def physical_id(value):
    return value.strip().casefold() if known(value) else ""


def evaluate(card, obs):
    if not isinstance(obs, dict):
        raise ValueError("observation 需要对象。")
    result = {"rule": card["rule"], "scope": card["scope"], "citations": card["citations"]}
    extras = list(unexpected_fields(SCHEMA, obs))
    if extras:
        return {**result, "status": "unknown", "issues": ["unexpected-field." + p for p in extras]}
    controller, memory = record(obs.get("controller")), record(obs.get("memory"))
    family = controller.get("family")
    if known(family) and family.casefold() not in PART:
        return {**result, "status": "inapplicable", "reason": "different-controller-family"}
    if known(memory.get("type")) and memory["type"].upper() != "DDR4":
        return {**result, "status": "inapplicable", "reason": "different-memory-type"}
    if type(memory.get("ranks")) is int and memory["ranks"] > 1:
        return {**result, "status": "inapplicable", "reason": "multi-rank"}
    if known(obs.get("dataTopology")) and obs["dataTopology"] != "point-to-point":
        return {**result, "status": "inapplicable", "reason": "different-data-topology"}

    issues = []
    def require_text(data, fields, prefix=""):
        issues.extend(prefix + field for field in fields if not known(data.get(field)))

    require_text(obs, ("boardId", "boardRevision", "bomReport", "pinMapReport", "dataTopology"))
    if floating_revision(obs.get("boardRevision")):
        issues.append("boardRevision.must-identify-a-fixed-revision")
    require_text(controller, ("ref", "part", "family"), "controller.")
    if known(family) and not re.fullmatch(PART[family.casefold()], str(controller.get("part", "")).upper()):
        issues.append("controller.part-family-mismatch")
    require_text(memory, ("type",), "memory.")
    if type(memory.get("ranks")) is not int or memory["ranks"] != 1:
        issues.append("memory.ranks")
    devices = records(memory.get("devices"))
    for i, dev in enumerate(devices):
        require_text(dev, ("ref", "part"), f"memory.devices[{i}].")
    widths = [dev.get("widthBits") for dev in devices]
    if any(type(w) is not int or w <= 0 for w in widths) or not widths:
        issues.append("memory.device-widths")
    elif widths not in ([16], [8, 8]):
        return {**result, "status": "inapplicable", "reason": "unsupported-memory-configuration"}
    parts = [dev.get("part") for dev in devices]
    if len(parts) == 2 and all(known(p) for p in parts) and parts[0] != parts[1]:
        return {**result, "status": "inapplicable", "reason": "nonidentical-x8-memories"}
    refs = [physical_id(dev.get("ref")) for dev in devices if known(dev.get("ref"))]
    if len(set(refs)) != len(devices) or physical_id(controller.get("ref")) in refs:
        issues.append("memory.device-designators")

    lane = obs.get("byte")
    if type(lane) is not int or lane not in (0, 1):
        issues.append("byte")
    pair = record(obs.get("dqs"))
    require_text(pair, ("id", "dramRef"), "dqs.")
    if type(pair.get("byte")) is not int or pair.get("byte") != lane or physical_id(pair.get("dramRef")) not in refs:
        issues.append("dqs.byte-or-memory-mismatch")

    dq = records(obs.get("dq"))
    pins = [record(pair.get("plus")), record(pair.get("minus")), *dq]
    for i, pin in enumerate(pins):
        label = ("dqs.plus", "dqs.minus")[i] if i < 2 else f"dq[{i-2}]"
        require_text(pin, PIN, label + ".")
    for field in PIN:
        values = [pin.get(field) for pin in pins if known(pin.get(field))]
        if field in ("controllerBall", "dramBall"):
            values = [physical_id(value) for value in values]
        if len(set(values)) != len(values):
            issues.append("nonunique-pin-map." + field)
    bits = [p.get("bit") for p in dq]
    if (type(lane) is not int or lane not in (0, 1) or len(bits) != 8 or any(type(b) is not int for b in bits)
            or sorted(bits) != list(range(lane * 8, lane * 8 + 8))):
        issues.append("dq.incomplete-or-mixed-byte")
    if any(physical_id(p.get("dramRef")) != physical_id(pair.get("dramRef")) for p in dq):
        issues.append("dq.dramRef")

    timing = record(obs.get("timing"))
    require_text(timing, ("report", "referenceId", "referenceDefinition"), "timing.")
    if timing.get("boardId") != obs.get("boardId") or timing.get("boardRevision") != obs.get("boardRevision"):
        issues.append("timing.board-or-revision-mismatch")
    if timing.get("basis") != "ti-stripline-equivalent-pcb" or timing.get("unit") != "ps":
        issues.append("timing.normalized-pcb-ps-required")
    if timing.get("measurement") != "reported-dq-to-differential-pair-skew":
        issues.append("timing.reported-pair-reference-required")
    if timing.get("direction") not in ("dq-minus-pair", "pair-minus-dq", "magnitude"):
        issues.append("timing.direction")
    rows = records(timing.get("rows"))
    by_net = {}
    for i, row in enumerate(rows):
        require_text(row, ("net", "sourceRow"), f"timing.rows[{i}].")
        if row.get("dqsPair") != pair.get("id") or row.get("referenceId") != timing.get("referenceId"):
            issues.append(f"timing.rows[{i}].pair-or-reference-mismatch")
        value = row.get("skewPs")
        if not isinstance(value, str) or not DECIMAL.fullmatch(value):
            issues.append(f"timing.rows[{i}].decimal-skew-required")
        elif timing.get("direction") == "magnitude" and Decimal(value) < 0:
            issues.append(f"timing.rows[{i}].negative-magnitude")
        if known(row.get("net")):
            by_net[row["net"]] = row
    if len(rows) != 8 or len(by_net) != 8 or set(by_net) != {p["net"] for p in dq if known(p.get("net"))}:
        issues.append("timing.rows-do-not-cover-mapped-byte")
    if issues:
        return {**result, "status": "unknown", "issues": issues}

    limit = Decimal(str(card["rule"]["inclusiveMaxAbsPs"]))
    results = []
    for pin in sorted(dq, key=lambda p: p["bit"]):
        row = by_net[pin["net"]]
        magnitude = Decimal(row["skewPs"]).copy_abs()
        results.append({**pin, "skewPs": row["skewPs"], "absoluteSkewPs": str(magnitude),
                        "dqsPair": pair["id"], "sourceRow": row["sourceRow"], "withinLimit": magnitude <= limit})
    peak = max(Decimal(r["absoluteSkewPs"]) for r in results)
    return {**result, "status": "within_reported_limit" if all(r["withinLimit"] for r in results) else "outside_reported_limit",
            "reportedPeak": {"absoluteSkewPs": str(peak),
                             "bits": [r["bit"] for r in results if Decimal(r["absoluteSkewPs"]) == peak]},
            "boardId": obs["boardId"], "boardRevision": obs["boardRevision"], "controller": controller, "byte": lane,
            "memory": memory, "dqs": pair, "bomReport": obs["bomReport"], "pinMapReport": obs["pinMapReport"],
            "timingReport": timing["report"],
            "referenceId": timing["referenceId"], "referenceDefinition": timing["referenceDefinition"],
            "direction": timing["direction"], "basis": timing["basis"], "rows": results}
