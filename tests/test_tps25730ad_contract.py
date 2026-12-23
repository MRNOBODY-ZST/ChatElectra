"""Synthetic register reads. No hardware, user files, credentials or network needed."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/design-integrated-sink/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    from tps25730ad_contract import MIN_READ_CLOCKS, audit_snapshot
finally:
    sys.path.pop(0)


# Literal bytes make the fixture independent of the parser's sizes and bit shifts.
SAMPLE = {
    0x1A: "05 0d 00 10 00 00",
    0x26: "05 00 30 00 00 80",
    0x30: "1d 03 f4 91 01 04 2c d1 02 00 2c b1 04 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00",
    0x33: "1d 02 f4 91 01 04 f4 91 41 86 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00",
    0x34: "06 f4 91 01 04 40 00",
    0x35: "04 f4 d1 07 13",
    0x37: "08 42 40 1f 19 64 90 41 06",
    0x40: "04 1c 00 00 00",
}


def snapshot():
    return {k: bytes.fromhex(v) for k, v in SAMPLE.items()}


def change(s, addr, start, length, value):
    size, body = s[addr][0], int.from_bytes(s[addr][1:], "little")
    updated = (body & ~(((1 << length) - 1) << start)) | (value << start)
    s[addr] = bytes([size]) + updated.to_bytes(size, "little")


def set_caps(s, addr, *objects):
    body = bytes([len(objects)]) + b"".join(v.to_bytes(4, "little") for v in objects)
    s[addr] = bytes([29]) + body.ljust(29, b"\0")


class Review(unittest.TestCase):
    def check(self, reads, status, issue=None):
        report = audit_snapshot(reads)
        self.assertEqual(report["status"], status, report)
        self.assertIs(report["load_authorized"], False)
        self.assertIs(report["firmware_authorized"], False)
        self.assertTrue(report["external_evidence_required"])
        if issue:
            self.assertIn(issue, report["issues"])
        return report

    def test_literal_three_source_two_sink(self):
        reads = snapshot()
        report = self.check(reads, "consistent_static")
        self.assertFalse(report["issues"])
        self.assertIn("0x33/0x37.policy_application_unverified", report["notes"])
        self.assertEqual(reads, snapshot())

    def test_wire_clock_floor_includes_all_eight_count_bytes(self):
        # Two address bytes, one sub-address, then the fixture's count byte and data.
        self.assertEqual(sum(len(frame) for frame in snapshot().values()), 98)
        self.assertEqual(MIN_READ_CLOCKS, sum(9 * (3 + len(frame)) for frame in snapshot().values()))
        self.assertEqual(MIN_READ_CLOCKS, 1098)
        self.assertAlmostEqual(2 * MIN_READ_CLOCKS / 400, 5.49)

    def test_single_and_seven_objects_with_pps(self):
        s = snapshot()
        set_caps(s, 0x30, 0x040191F4)
        set_caps(s, 0x33, 0x040191F4)
        self.check(s, "consistent_static")
        set_caps(s, 0x30, 0x040191F4, 0x0002D12C, 0x0004B12C, 0x0006412C,
                 0x40000000 | 400 << 20 | 100 << 10 | 100,
                 0x80000000 | 400 << 20 | 100 << 10 | 300,
                 0xC0000000 | 110 << 17 | 33 << 8 | 60)
        self.check(s, "consistent_static")

    def test_ignored_slots_are_not_offers(self):
        s = snapshot()
        change(s, 0x30, 0, 3, 1)
        report = self.check(s, "consistent_static")
        self.assertIn("0x30.ignored_nonzero_unused_slots", report["notes"])
        change(s, 0x35, 28, 4, 2)
        self.check(s, "inconsistent", "0x30/0x35.object_position_out_of_range")

    def test_auto_fields_do_not_take_host_values(self):
        s = snapshot()
        s[0x37] = bytes.fromhex("08 76 40 1f 00 00 00 40 06")
        report = self.check(s, "consistent_static")
        self.assertIn("0x37.auto_fields_checked_via_sink_caps_only", report["notes"])
        change(s, 0x33, 8, 10, 300)
        self.check(s, "inconsistent", "0x33.expected_fixed_5v_5a")

    def test_orientation_nonzero_rp_and_vbus(self):
        for cc in (1, 2, 3):
            s = snapshot()
            change(s, 0x1A, 1, 4, 15)
            change(s, 0x1A, 20, 2, 2)
            change(s, 0x40, 2, 2, cc)
            self.check(s, "consistent_static")

    def test_flags_can_match_without_data_or_no_suspend(self):
        s = snapshot()
        for addr, start, size in [(0x33, 34, 1), (0x35, 24, 2), (0x37, 1, 1)]:
            change(s, addr, start, size, 0)
        self.check(s, "consistent_static")

    def test_all_frames_individually_mandatory(self):
        for addr in SAMPLE:
            with self.subTest(addr=addr):
                s = snapshot()
                del s[addr]
                self.check(s, "invalid_input", f"0x{addr:02X}.missing")

    def test_short_or_long_or_wrong_count_all_frames(self):
        for addr, raw in snapshot().items():
            for bad in [raw[:-1], raw + b"\0", raw[1:], b"\0" + raw[1:], b"", b"\xff" + raw[1:]]:
                with self.subTest(addr=addr, size=len(bad)):
                    self.check({**snapshot(), addr: bad}, "invalid_input")

    def test_strict_dictionary_and_types(self):
        for value in [None, 4, 5.0, True, [], {}, bytearray(6), "05 0d 00 10 00 00"]:
            self.check({**snapshot(), 0x1A: value}, "invalid_input")
        for value in [None, 4, True, [], {}, {**snapshot(), 0x08: b""}, {**snapshot(), "0x1A": b""}]:
            self.check(value, "invalid_input")
        s = snapshot()
        s[26.0] = s.pop(0x1A)
        self.check(s, "invalid_input")

    def test_single_bit_mutations_cannot_bypass_decisive_fields(self):
        # Limit the assertion to the reviewed profile. Unused slots and unrelated
        # PDOs, orientation, Rp, tie-breaker and some computed settings can vary.
        fields = {
            0x1A: set(range(40)) - {1, 4}, 0x26: range(40),
            0x30: range(3, 40), 0x33: range(72), 0x34: range(48),
            0x35: set(range(32)) - {23}, 0x37: set(range(64)) - {0, 2},
            0x40: set(range(32)) - {2, 3},
        }
        for addr, raw in snapshot().items():
            for bit in range(8 * (len(raw) - 1)):
                with self.subTest(addr=addr, bit=bit):
                    reads = snapshot()
                    payload = bytearray(raw)
                    payload[1 + bit // 8] ^= 1 << (bit % 8)
                    reads[addr] = bytes(payload)
                    result = audit_snapshot(reads)
                    if bit in fields[addr]:
                        self.assertIn(result["status"], ("inconsistent", "unsupported"))
                    self.assertIs(result["load_authorized"], False)
                    self.assertIs(result["firmware_authorized"], False)
                    self.assertIn("0x33/0x37.policy_application_unverified", result["notes"])

    def test_one_reversed_payload(self):
        for addr, raw in snapshot().items():
            with self.subTest(addr=addr):
                s = {**snapshot(), addr: raw[:1] + raw[:0:-1]}
                self.assertNotEqual(audit_snapshot(s)["status"], "consistent_static")

    def test_reserved_bits_for_every_register(self):
        for addr, bit in [(0x1A, 39), (0x26, 37), (0x30, 3), (0x33, 7),
                          (0x34, 42), (0x35, 22), (0x37, 7), (0x37, 62), (0x40, 13)]:
            with self.subTest(addr=addr, bit=bit):
                s = snapshot()
                change(s, addr, bit, 1, 1)
                self.check(s, "unsupported", f"0x{addr:02X}.reserved_bits")

    def test_status_fault_reset_and_wrong_role(self):
        for addr, field, width, value in [
            (0x1A, 0, 1, 0), (0x1A, 1, 3, 5), (0x1A, 5, 1, 1), (0x1A, 6, 1, 1),
            (0x1A, 20, 2, 0), (0x1A, 20, 2, 3), (0x1A, 24, 2, 1), (0x1A, 24, 2, 3),
            (0x26, 38, 2, 1), (0x26, 12, 3, 0), (0x26, 12, 3, 1),
            (0x40, 2, 2, 0), (0x40, 4, 2, 2), (0x40, 6, 1, 1), (0x40, 8, 5, 4),
            (0x40, 16, 6, 8), (0x40, 22, 6, 3),
        ]:
            with self.subTest(addr=addr, field=field, value=value):
                s = snapshot()
                change(s, addr, field, width, value)
                self.check(s, "inconsistent")

    def test_reserved_and_unlisted_codes_do_not_claim_known_events(self):
        for addr, field, width, values, issue in [
            (0x1A, 24, 2, (2,), "0x1A.unknown_legacy_code"),
            (0x26, 38, 2, (0, 3), "0x26.reserved_power_source"),
            (0x26, 12, 3, (2, 4, 5, 6, 7), "0x26.unknown_pp3_switch"),
            (0x40, 8, 5, (2, 3), "0x40.reserved_soft_reset_code"),
        ]:
            for value in values:
                with self.subTest(addr=addr, field=field, value=value):
                    s = snapshot()
                    change(s, addr, field, width, value)
                    result = self.check(s, "unsupported", issue)
                    self.assertEqual(result["issues"], [issue])

    def test_all_pd_history_codes_against_named_values(self):
        # SPMU380 table 4-12, expressed as decimal values independently of the parser.
        for field, width, named in [
            (8, 5, {1, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 23, 24, 25, 26, 27}),
            (16, 6, {1, 2, 3, 4, 6, 7, 8, 9, 10, 17}),
            (22, 6, {3, 4, 8}),
        ]:
            for value in range(1 << width):
                with self.subTest(field=field, value=value):
                    s = snapshot()
                    change(s, 0x40, field, width, value)
                    expected = "inconsistent" if value in named else "unsupported" if value else "consistent_static"
                    result = self.check(s, expected)
                    self.assertEqual("0x40.reset_or_error_history" in result["issues"], value in named)

    def test_known_fault_precedes_unknown_code_without_losing_either(self):
        s = snapshot()
        change(s, 0x40, 8, 5, 2)
        change(s, 0x40, 16, 6, 8)
        result = self.check(s, "inconsistent", "0x40.reset_or_error_history")
        self.assertIn("0x40.reserved_soft_reset_code", result["issues"])
        change(s, 0x26, 38, 2, 3)
        change(s, 0x26, 12, 3, 1)
        result = self.check(s, "inconsistent", "0x26.reserved_power_source")
        self.assertIn("0x26.expected_vbus_and_pphv_on", result["issues"])
        del s[0x1A]
        self.check(s, "invalid_input", "0x1A.missing")

    def test_no_contract_or_source_or_sink(self):
        for addr in (0x30, 0x33, 0x34, 0x35):
            s = snapshot()
            s[addr] = s[addr][:1] + bytes(s[addr][0])
            self.check(s, "inconsistent")

    def test_wrong_object_position_including_bit31(self):
        for pos in (0, 2, 3, 7, 9, 15):
            s = snapshot()
            change(s, 0x35, 28, 4, pos)
            self.check(s, "inconsistent", "0x35.expected_first_source_pdo")

    def test_all_request_current_and_fault_bits(self):
        for field, width, value in [(0, 10, 499), (10, 10, 499), (0, 10, 501), (10, 10, 501),
                                    (27, 1, 1), (26, 1, 1), (25, 1, 0), (24, 1, 0)]:
            s = snapshot()
            change(s, 0x35, field, width, value)
            self.check(s, "inconsistent")

    def test_matching_invalid_offer_and_active(self):
        for invalid in [0, 0x0401912C, 0x0402D1F4, 0x040191F5, 0x864191F4, 0xC0DC213C]:
            s = snapshot()
            set_caps(s, 0x30, invalid)
            change(s, 0x34, 0, 32, invalid)
            self.check(s, "inconsistent", "0x34.expected_fixed_5v_5a")

    def test_active_source_mismatch_in_control_only(self):
        s = snapshot()
        change(s, 0x30, 8 + 27, 1, 1)
        self.check(s, "inconsistent", "0x30/0x34.selected_pdo_differs")
        s = snapshot()
        change(s, 0x34, 32, 10, 0)
        self.check(s, "unsupported", "0x30/0x34.first_pdo_control_mapping")

    def test_bad_additional_source_objects(self):
        for bad in [0, 0x0002D000, 0x0002D1F5, 0x8642D000, 0x4642D3FF]:
            s = snapshot()
            set_caps(s, 0x30, 0x040191F4, bad)
            self.check(s, "inconsistent")
        for extra in [0x000191F4, 0x0402D12C, 0xD1234567, 0xC0000000, 0xC0DD213C]:
            s = snapshot()
            set_caps(s, 0x30, 0x040191F4, extra)
            self.check(s, "unsupported")

    def test_literal_battery_offer_cannot_outrank_the_5v_contract(self):
        # Equal 25 W at 5 V is a permitted tie. One 250 mW step more
        # or 100 W in the same window contradicts the selected fixed PDO.
        for tail, expected in [
            ("64 90 41 46", "consistent_static"),
            ("65 90 41 46", "inconsistent"),
            ("90 91 41 46", "inconsistent"),
        ]:
            with self.subTest(battery=tail):
                s = snapshot()
                s[0x30] = bytes.fromhex("1D 02 F4 91 01 04 " + tail) + bytes(20)
                result = self.check(s, expected)
                if expected == "inconsistent":
                    self.assertIn("0x30.pdo2.battery_exceeds_5a_at_max_voltage", result["issues"])

    def test_battery_range_and_power_boundary_in_physical_units(self):
        for vmin, vmax in [(5, 5), (5, 20), (9, 15), (15, 20)]:
            for units in range(1024):
                with self.subTest(vmin=vmin, vmax=vmax, power_units=units):
                    s = snapshot()
                    extra = 0x40000000 | ((vmax * 20) << 20) | ((vmin * 20) << 10) | units
                    set_caps(s, 0x30, 0x040191F4, extra)
                    power_mw = 250 * units
                    if power_mw == 0 or power_mw > vmax * 5000:
                        self.check(s, "inconsistent")
                    elif power_mw > vmin * 5000:
                        self.check(s, "unsupported", "0x30.pdo2.battery_over_5a_at_min_voltage")
                    else:
                        self.check(s, "consistent_static")

    def test_variable_current_units_do_not_use_battery_power_rule(self):
        s = snapshot()
        set_caps(s, 0x30, 0x040191F4, 0x864191F4)
        self.check(s, "consistent_static")
        set_caps(s, 0x30, 0x040191F4, 0x864191F5)
        self.check(s, "inconsistent", "0x30.pdo2.power_or_current_range")

    def test_bad_voltage_window_cannot_prove_battery_overcurrent(self):
        for extra in (0x4002D12C, 0x4004B12C, 0x4642D12C):
            with self.subTest(extra=extra):
                s = snapshot()
                set_caps(s, 0x30, 0x040191F4, extra)
                result = self.check(s, "unsupported", "0x30.pdo2.outside_supported_spr_voltage")
                self.assertNotIn("0x30.pdo2.battery_exceeds_5a_at_max_voltage", result["issues"])

    def test_combined_status_and_path_codes(self):
        for source in range(4):
            for switch in range(8):
                for legacy in range(4):
                    for rp in range(4):
                        s = snapshot()
                        change(s, 0x26, 38, 2, source)
                        change(s, 0x26, 12, 3, switch)
                        change(s, 0x1A, 24, 2, legacy)
                        change(s, 0x40, 2, 2, rp)
                        with self.subTest(source=source, switch=switch, legacy=legacy, rp=rp):
                            if source == 1 or switch in (0, 1) or legacy in (1, 3) or rp == 0:
                                self.check(s, "inconsistent")
                            elif (source, switch, legacy) == (2, 3, 0):
                                self.check(s, "consistent_static")
                            else:
                                self.check(s, "unsupported")

    def test_bad_sink_profiles(self):
        for extra in [0x464191F4, 0x8641912C, 0x8B4191F4, 0x0002D1F4]:
            s = snapshot()
            set_caps(s, 0x33, 0x040191F4, extra)
            self.check(s, "unsupported", "0x33.unsupported_sink_capabilities")
        s = snapshot()
        change(s, 0x33, 8 + 28, 1, 1)
        self.check(s, "unsupported", "0x33.unexpected_sink_flags")

    def test_policy_and_window(self):
        for field, width, value in [(6, 1, 0), (3, 1, 1), (12, 10, 300), (22, 10, 99),
                                    (32, 10, 180), (42, 10, 95), (52, 10, 60), (1, 1, 0)]:
            with self.subTest(field=field):
                s = snapshot()
                change(s, 0x37, field, width, value)
                self.check(s, "inconsistent")
        for mode in (1, 2):
            s = snapshot()
            change(s, 0x37, 4, 2, mode)
            self.check(s, "unsupported")

    def test_host_auto_policy_and_fallback_cannot_establish_freshness(self):
        s = snapshot()
        change(s, 0x37, 0, 32, 0)
        self.check(s, "inconsistent", "0x37.mismatch_shutdown_not_configured")
        for compute in (0, 1):
            for voltage in (0, 3):
                s = snapshot()
                change(s, 0x37, 2, 1, compute)
                change(s, 0x37, 4, 2, voltage)
                if compute:
                    change(s, 0x37, 22, 10, 0)
                if voltage:
                    change(s, 0x37, 32, 20, 0)
                result = self.check(s, "consistent_static")
                self.assertIn("0x33/0x37.policy_application_unverified", result["notes"])
                self.assertEqual("0x37.auto_fields_checked_via_sink_caps_only" in result["notes"],
                                 bool(compute or voltage))
                change(s, 0x37, 52, 10, 99)
                self.check(s, "inconsistent", "0x37.expected_25w_threshold_and_5a_max")


class CommandLine(unittest.TestCase):
    def run_cli(self, data, code, *args):
        cmd = [sys.executable, "-B"] + (["-O"] if sys.flags.optimize else [])
        cmd += [str(SCRIPTS / "tps25730ad_contract.py"), *args]
        proc = subprocess.run(cmd, input=data, capture_output=True, timeout=10, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout)
        self.assertEqual(proc.stderr, b"")
        self.assertNotIn(b"do_not_echo", proc.stdout)
        result = json.loads(proc.stdout)
        expected = ("consistent_static", "inconsistent", "invalid_input", "unsupported")
        self.assertEqual(result["status"], expected[code])
        self.assertIs(result["load_authorized"], False)
        self.assertIs(result["firmware_authorized"], False)

    def test_status_and_cli(self):
        data = json.dumps({hex(k): v for k, v in SAMPLE.items()}).encode()
        self.run_cli(data, 0)
        self.run_cli(data.replace(b"05 0d", b"05 00"), 1)
        self.run_cli(data.replace(b"05 0d", b"05 8d"), 3)
        self.run_cli(data, 2, "do_not_echo")

    def test_cli_regression_inputs(self):
        data = json.dumps({hex(k): v for k, v in SAMPLE.items()}).encode()
        self.run_cli(data.replace(b"05 00 30 00 00 80", b"05 00 30 00 00 c0"), 3)
        self.run_cli(data.replace(b"04 1c 00 00 00", b"04 1c 02 00 00"), 3)
        self.run_cli(data.replace(b"2c d1 02 00 2c b1 04 00", b"2c d1 02 00 90 91 41 46"), 1)

    def test_duplicate_in_otherwise_valid_snapshot(self):
        data = json.dumps({hex(k): v for k, v in SAMPLE.items()}).encode()
        for key in (b"0x1A", b"0x1a"):
            self.run_cli(b'{"' + key + b'":"05 00 00 00 00 00",' + data[1:], 2)
        self.run_cli(b" " * (4096 - len(data)) + data, 0)
        self.run_cli(b" " * (4097 - len(data)) + data, 2)

    def test_bad_json_types_duplicates_and_lengths(self):
        for data in [b"[]", b"{", b"\xff", b" " * 4097, b"[" * 2000 + b"]" * 2000,
                     b'{"0x1A":"05","0x1a":"06"}', b'{"0x1a":true}', b'{"0x30":{}}',
                     b'{"0x1a":"do_not_echo"}', b'{"0x37":"A"}', b'{"0x35":"0x01"}',
                     b'{"0x34":"04:00"}', b'{"0x08":"01 00"}']:
            with self.subTest(size=len(data)):
                self.run_cli(data, 2)


if __name__ == "__main__":
    unittest.main()
