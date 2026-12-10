"""Check the behavioral SPICE result at three pack voltages against the frozen PCB netlist."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = {
    "U1": ["STAT", "GND", "CHG_BAT", "VBUS", "PROG"],
    "U2": ["GND", "RAMP", "CLOCK", "SYS", "CONT", "RAMP", "DISCH", "SYS"],
    "U3": ["BUF", "GND", "RAMP", "BUF", "SYS"],
    "Q1": ["BASE", "SINK_E", "LED_K"],
    "D1": ["LED_K", "SYS"],
    "JP1": ["CHG_BAT", "PACK", "SYS"],
    "R3": ["PROG", "GND"],
    "R4": ["SYS", "DISCH"], "R5": ["DISCH", "RAMP"],
    "C3": ["RAMP", "GND"], "R6": ["BUF", "BASE"], "R7": ["SINK_E", "GND"],
}


def verify_inputs():
    design = json.loads((HERE / "board.json").read_text(encoding="utf-8"))
    parts = {item["ref"]: item for item in design["parts"]}
    for ref, nets in PINS.items():
        assert parts[ref]["pins"] == {str(i): n for i, n in enumerate(nets, 1)}, ref
    assert parts["J1"]["pins"]["A5"] == "CC1" and parts["J1"]["pins"]["B5"] == "CC2"
    for index in (1, 2):
        r = parts[f"R{index}"]
        assert r["pins"] == {"1": f"CC{index}", "2": "GND"} and r["value"] == "5.1 kΩ"
    expected = {"R3": "20 kΩ", "R4": "10 kΩ", "R5": "47 kΩ", "C3": "47 µF X5R", "R6": "1 kΩ", "R7": "330 Ω"}
    for ref, value in expected.items():
        assert parts[ref]["value"] == value, ref


def simulate(exe):
    verify_inputs()
    version = subprocess.check_output([exe, "--version"], text=True, stderr=subprocess.STDOUT)
    engine = re.search(r"ngspice-\d+", version).group()
    source = (HERE / "breather.cir").read_text(encoding="ascii")
    rows = []
    with tempfile.TemporaryDirectory(prefix="555-transient-") as folder:
        for voltage in (3.0, 3.7, 4.2):
            deck = Path(folder) / "test.cir"
            deck.write_text(source.replace(".param VPACK=3.7", f".param VPACK={voltage}"), encoding="ascii")
            log = subprocess.check_output([exe, "-b", str(deck)], text=True, stderr=subprocess.STDOUT)
            def measured(metric):
                match = re.search(rf"^{metric}\s*=\s*([-+.\deE]+)", log, re.M)
                if not match:
                    raise ValueError(f"Missing ngspice measurement {metric} at {voltage} V")
                return float(match[1])
            period = measured("t_rise")
            low, high = (1000 * measured(k) for k in ("led_low", "led_high"))
            assert abs(period - math.log(2)*(10e3+2*47e3)*47e-6) < 0.025
            assert 0 < low < high < 10 and high / low > 1.5
            rows.append({"vPack": voltage, "periodSeconds": period, "ledModelMinMa": round(low, 5),
                         "ledModelMaxMa": round(high, 5)})
    return {"engine": engine, "temperatureC": 25, "deckSha256LF": hashlib.sha256(source.encode()).hexdigest(),
            "model": "TLC555 threshold latch and discharge switch; ideal buffer; generic red LED and NPN. RUN only.",
            "chargeCurrentNominalMa": 50, "chargeModel": "1000/20 kOhm datasheet calculation; charge not simulated",
            "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    output = json.dumps(simulate(args.ngspice), indent=2) + "\n"
    if args.out:
        with args.out.open("x", encoding="utf-8") as target:
            target.write(output)
    print(output)
