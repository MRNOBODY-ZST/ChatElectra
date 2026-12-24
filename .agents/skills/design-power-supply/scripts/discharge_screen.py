"""Screen isolated input/output capacitor discharge after loss of source.

No regulator, diode, clamps, load foldback or cable effects are simulated.
Report the first meeting of Vout - Vin = delta, including a meeting at
a voltage floor. Stop at the first supplied load-model floor, even when
one current is zero. Never interpret a missing crossing as a safety pass.
"""
import argparse
import json
import math
from fractions import Fraction


def discharge(*, vin_v, vout_v, cin_uf, cout_uf, input_ma, output_ma,
              delta_v, input_floor_v, output_floor_v):
    """Voltages relative to one ground. Currents drain each node independently."""
    fields = locals().copy()
    if any(type(x) not in (float, int) or (isinstance(x, float) and not math.isfinite(x)) or x < 0
           for x in fields.values()):
        raise ValueError("finite nonnegative inputs required")
    if min(vin_v, vout_v, cin_uf, cout_uf) <= 0:
        raise ValueError("positive voltage and effective capacitance required")
    if input_floor_v > vin_v or output_floor_v > vout_v:
        raise ValueError("initial rail below its specified load model floor")
    # Exact decimal input ratios keep a near miss distinct from a simultaneous
    # threshold and floor. Convert to float only for the JSON report.
    def ratio(value):
        return Fraction(str(value))

    def number(value):
        if value is None:
            return None
        try:
            output = float(value)
        except OverflowError as exc:
            raise ValueError("result outside numeric range") from exc
        if value and output == 0:
            raise ValueError("result outside numeric range")
        return output

    rails = (ratio(vin_v), ratio(vout_v))
    floors = (ratio(input_floor_v), ratio(output_floor_v))
    slopes = (ratio(input_ma) / ratio(cin_uf), ratio(output_ma) / ratio(cout_uf))
    limits = [(v - f) / s * 1000 if s else None
              for v, f, s in zip(rails, floors, slopes)]
    horizon = min((t for t in limits if t is not None), default=None)
    headroom = rails[0] + ratio(delta_v) - rails[1]
    speed = slopes[0] - slopes[1]  # V/ms
    hit = None
    if headroom <= 0:
        hit = Fraction(0)
        result = "at-or-above-at-start"
    elif speed <= 0:
        result = "nonclosing"
    else:
        t = headroom / speed * 1000
        if t > horizon:
            result = "floor-first"
        else:
            hit = t
            result = "at-floor" if t == horizon else "within-window"
    event = None
    if hit is not None:
        event = dict(time_us=number(hit), vin_v=number(rails[0] - slopes[0] * hit / 1000),
                     vout_v=number(rails[1] - slopes[1] * hit / 1000))
    return dict(model="isolated constant-current discharge only", inputs=fields,
                result=result, event=event, valid_until_us=number(horizon),
                floor_times_us=dict(input=number(limits[0]), output=number(limits[1])),
                falling_v_per_ms=dict(input=number(slopes[0]), output=number(slopes[1])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key, desc in (
        ("vin-v", "initial input V"), ("vout-v", "initial output V"),
        ("cin-uf", "effective isolated input uF"), ("cout-uf", "effective isolated output uF"),
        ("input-ma", "independent drain on input node, mA"),
        ("output-ma", "independent drain on output node, mA"),
        ("delta-v", "nonnegative differential to screen, V"),
        ("input-floor-v", "minimum Vin for assumed input drain, V"),
        ("output-floor-v", "minimum Vout for assumed output drain, V"),
    ):
        parser.add_argument("--" + key, type=float, required=True, help=desc)
    try:
        print(json.dumps(discharge(**vars(parser.parse_args())), allow_nan=False))
    except (ValueError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
