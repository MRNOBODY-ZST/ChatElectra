"""Offline TPS25730AD VBUS-powered, fixed 5 V / 5 A evidence review (SPMU380).

No equipment access. Static consistency cannot authorize firmware or a load.
Each read is a byte count followed by the entire register, low byte first.
"""

import json
import re
import sys


# SPMU380, July 2026, tables 4-5 through 4-12. Count byte is additional.
LENGTHS = {0x1A: 5, 0x26: 5, 0x30: 29, 0x33: 29, 0x34: 6, 0x35: 4, 0x37: 8, 0x40: 4}
# Fig. 2-3: address+W, register, address+R, Byte Count, payload. Include ACK/NACK clocks.
MIN_READ_CLOCKS = 9 * sum(4 + length for length in LENGTHS.values())
MAX_INPUT = 4096
V5 = 100   # 50 mV units
A5 = 500   # 10 mA units
W25 = 100  # 250 mW units

# SPMU380 Table 4-12. Zero means no history. Only named nonzero codes
# are evidence of a particular event. Unknown codes still block the review.
PD_HISTORY = (
    ("soft_reset", 8, 5, frozenset({1, 4, *range(6, 0x15), *range(0x17, 0x1C)})),
    ("hard_reset", 16, 6, frozenset({1, 2, 3, 4, 6, 7, 8, 9, 0x0A, 0x11})),
    ("error_recovery", 22, 6, frozenset({3, 4, 8})),
)


def _report(status, issues, notes=()):
    return {
        "scope": "TPS25730AD VBUS only, fixed 5 V / 5 A, single snapshot",
        "status": status,
        "issues": issues,
        "notes": list(notes),
        "load_authorized": False,
        "firmware_authorized": False,
        "external_evidence_required": [
            "Capture identity, byte order, freshness and stable repeated reads",
            "Proof that 0x33/0x37 settings applied to the observed negotiation",
            "5 A e-marked cable, source and independent PD trace through PS_RDY",
            "Measured VBUS and PPHV, protection, transients, disconnects and temperature",
        ],
    }


def _decode(reads):
    if type(reads) is not dict or any(type(k) is not int or k not in LENGTHS for k in reads):
        return {}, ["expected_exact_register_addresses"]
    values, errors = {}, []
    for addr, size in LENGTHS.items():
        data = reads.get(addr)
        tag = f"0x{addr:02X}"
        if addr not in reads:
            errors.append(tag + ".missing")
        elif type(data) is not bytes:
            errors.append(tag + ".expected_bytes")
        elif len(data) != size + 1:
            errors.append(tag + ".wrong_frame_size")
        elif data[0] != size:
            errors.append(tag + ".wrong_byte_count")
        else:
            values[addr] = int.from_bytes(data[1:], "little")
    return values, errors


def _pdos(word, tag, errors, notes):
    count = word & 7
    if not count:
        errors.append(tag + ".no_valid_pdos")
    if word >> (8 + 32 * count):
        # The TRM defines only the first count slots as valid.
        notes.append(tag + ".ignored_nonzero_unused_slots")
    return [(word >> (8 + 32 * i)) & 0xFFFFFFFF for i in range(count)]


def _source_caps(pdos, errors, unsupported):
    """Check advertised objects. Only PDO 1 can support this contract profile."""
    last_type = -1
    last_voltage = {}
    for index, pdo in enumerate(pdos, 1):
        tag = f"0x30.pdo{index}."
        kind, v, low = pdo >> 30, (pdo >> 10) & 1023, pdo & 1023
        if not pdo:
            errors.append(tag + "empty")
            continue
        if kind < last_type:
            unsupported.append(tag + "noncanonical_type_order")
        last_type = kind
        if kind == 0:  # Fixed. Peak current is separate from maximum current.
            if pdo & (1 << 22) or (index > 1 and pdo >> 23):
                unsupported.append(tag + "unknown_fixed_flags")
            if not V5 <= v <= 400 or not 1 <= low <= A5:
                errors.append(tag + "fixed_range")
            elif v not in (V5, 180, 240, 300, 400):
                unsupported.append(tag + "unreviewed_fixed_voltage")
            order_key = v
        elif kind in (1, 2):  # Battery uses 250 mW, variable uses 10 mA.
            vmax = (pdo >> 20) & 1023
            supported_range = V5 <= v <= vmax <= 400
            if not supported_range:
                unsupported.append(tag + "outside_supported_spr_voltage")
            if not 1 <= low <= (400 if kind == 1 else A5):
                errors.append(tag + "power_or_current_range")
            elif kind == 1 and supported_range:
                # At 5 A, one 50 mV voltage unit gives one 250 mW power unit.
                # Above the maximum-voltage bound even the best case exceeds 5 A.
                # Between the two bounds suitability over the full range is unknown.
                if low > vmax:
                    errors.append(tag + "battery_exceeds_5a_at_max_voltage")
                elif low > v:
                    unsupported.append(tag + "battery_over_5a_at_min_voltage")
            order_key = v
        else:
            if (pdo >> 28) & 3:
                unsupported.append(tag + "unsupported_apdo")
                continue
            if pdo & ((3 << 25) | (1 << 16) | (1 << 7)):
                unsupported.append(tag + "unknown_pps_flags")
            vmin, vmax = (pdo >> 8) & 255, (pdo >> 17) & 255
            if not 33 <= vmin <= vmax <= 210 or not 1 <= (pdo & 127) <= 100:
                unsupported.append(tag + "outside_supported_pps_range")
            order_key = vmax
        if order_key <= last_voltage.get(kind, -1):
            unsupported.append(tag + "duplicate_or_unsorted_voltage")
        last_voltage[kind] = order_key


def _check_contract(r, errors, unsupported, notes):
    src = _pdos(r[0x30], "0x30", errors, notes)
    snk = _pdos(r[0x33], "0x33", errors, notes)
    _source_caps(src, errors, unsupported)
    active, request, auto = r[0x34] & 0xFFFFFFFF, r[0x35], r[0x37]
    position = request >> 28
    if not active or not request:
        errors.append("0x34/0x35.missing_explicit_contract")
    if position != 1:
        errors.append("0x35.expected_first_source_pdo")
    if not 1 <= position <= len(src):
        errors.append("0x30/0x35.object_position_out_of_range")
    elif src[position - 1] != active:
        errors.append("0x30/0x34.selected_pdo_differs")
    if src and (r[0x34] >> 32) & 1023 != (src[0] >> 20) & 1023:
        # The exact packing is a profile assumption, see references/tps25730ad-contract.md.
        unsupported.append("0x30/0x34.first_pdo_control_mapping")
    for tag, pdo in (("0x30", src[0] if src else 0), ("0x33", snk[0] if snk else 0),
                     ("0x34", active)):
        if pdo >> 30 or (pdo >> 10) & 1023 != V5 or pdo & 1023 != A5:
            errors.append(tag + ".expected_fixed_5v_5a")
    if snk:
        # This profile is sink-only with no higher voltage, external power or FRS.
        flags = (snk[0] >> 20) & 1023
        if flags & ~(1 << 6):
            unsupported.append("0x33.unexpected_sink_flags")
        if (snk[0] >> 26) & 1 != (request >> 25) & 1:
            errors.append("0x33/0x35.usb_communication_mismatch")
        expected_variable = (2 << 30) | (V5 << 20) | (V5 << 10) | A5
        if len(snk) > 1 and snk[1:] != [expected_variable]:
            unsupported.append("0x33.unsupported_sink_capabilities")
    if request & (3 << 26):
        errors.append("0x35.giveback_or_capability_mismatch")
    if (request >> 10) & 1023 != A5 or request & 1023 != A5:
        errors.append("0x35.expected_both_currents_5a")
    if (request >> 24) & 1 != (auto >> 1) & 1:
        errors.append("0x35/0x37.no_usb_suspend_mismatch")

    # SPMU380 table 4-11 and section 6.1. Writing the policy does not itself
    # renegotiate an existing contract. The capture cannot establish ordering.
    notes.append("0x33/0x37.policy_application_unverified")
    if not (auto & 64) or auto & 8:
        errors.append("0x37.mismatch_shutdown_not_configured")
    if (auto >> 52) & 1023 != W25 or (auto >> 12) & 1023 != A5:
        errors.append("0x37.expected_25w_threshold_and_5a_max")
    if not (auto & 4) and (auto >> 22) & 1023 != W25:
        errors.append("0x37.expected_25w_host_minimum")
    voltage_mode = (auto >> 4) & 3
    if voltage_mode in (1, 2):
        unsupported.append("0x37.mixed_voltage_calculation")
    elif voltage_mode == 0:
        if (auto >> 32) & 1023 != V5 or (auto >> 42) & 1023 != V5:
            errors.append("0x37.expected_5v_host_window")
    if voltage_mode == 3 or auto & 4:
        notes.append("0x37.auto_fields_checked_via_sink_caps_only")


def _check_port(status, path, pd, errors, unsupported):
    """SPMU380 Tables 4-5, 4-6 and 4-12, including reserved enumerations."""
    if not status & 1 or (status >> 1) & 7 not in (6, 7) or status & 0x60:
        errors.append("0x1A.expected_attached_ufp_sink")
    legacy = (status >> 24) & 3
    if legacy == 2:
        unsupported.append("0x1A.unknown_legacy_code")
    if legacy in (1, 3) or (status >> 20) & 3 not in (1, 2):
        errors.append("0x1A.legacy_or_bad_vbus")

    source, switch = path >> 38, (path >> 12) & 7
    if source in (0, 3):
        unsupported.append("0x26.reserved_power_source")
    if switch not in (0, 1, 3):
        unsupported.append("0x26.unknown_pp3_switch")
    if source == 1 or switch in (0, 1):
        errors.append("0x26.expected_vbus_and_pphv_on")

    if (pd >> 4) & 7 != 1 or not (pd & 12):
        errors.append("0x40.expected_sink_with_rp")
    known_event = False
    for field, shift, width, codes in PD_HISTORY:
        code = (pd >> shift) & ((1 << width) - 1)
        if code in codes:
            known_event = True
        elif field == "soft_reset" and code in (2, 3):
            unsupported.append("0x40.reserved_soft_reset_code")
        elif code:
            unsupported.append(f"0x40.unknown_{field}_code")
    if known_event:
        errors.append("0x40.reset_or_error_history")


def audit_snapshot(reads):
    """Review {integer_register: bytes_including_count}. No device or file I/O."""
    r, errors = _decode(reads)
    if errors:
        return _report("invalid_input", errors)
    unsupported, notes = [], []
    # Unknown/reserved bits require manual version review, even in valid-length packets.
    allowed = {
        0x1A: (3 << 24) | (3 << 20) | 0x7F,
        0x26: (3 << 38) | (7 << 12),
        0x30: ~0xF8, 0x33: ~0xF8,
        0x34: (1 << 42) - 1,
        0x35: ~(7 << 20),
        0x37: ((1 << 62) - 1) & ~0xF80,
        0x40: (0xFFF << 16) | (31 << 8) | 0x7C,
    }
    for addr, mask in allowed.items():
        if r[addr] & ~mask:
            unsupported.append(f"0x{addr:02X}.reserved_bits")
    _check_port(r[0x1A], r[0x26], r[0x40], errors, unsupported)
    _check_contract(r, errors, unsupported, notes)
    if errors:
        return _report("inconsistent", errors + unsupported, notes)
    if unsupported:
        return _report("unsupported", unsupported, notes)
    return _report("consistent_static", [], notes)


def _parse_pairs(pairs):
    result = {}
    for key, value in pairs:
        if not re.fullmatch(r"0[xX][0-9a-fA-F]{2}", key):
            raise ValueError
        addr = int(key, 16)
        if addr in result or addr not in LENGTHS or type(value) is not str:
            raise ValueError
        if not re.fullmatch(r"[0-9a-fA-F]{2}(?: *[0-9a-fA-F]{2})*", value):
            raise ValueError
        result[addr] = bytes.fromhex(value)
    return result


def main():
    """Read a bounded JSON object from stdin. Never echo input or take file paths."""
    try:
        if len(sys.argv) != 1:
            raise ValueError
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT:
            raise ValueError
        reads = json.loads(raw.decode("ascii"), object_pairs_hook=_parse_pairs)
        report = audit_snapshot(reads)
    except (ValueError, RecursionError, OSError):
        report = _report("invalid_input", ["expected_bounded_ascii_json_hex_frames_on_stdin"])
    print(json.dumps(report, indent=2))
    return {"consistent_static": 0, "inconsistent": 1, "invalid_input": 2, "unsupported": 3}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
