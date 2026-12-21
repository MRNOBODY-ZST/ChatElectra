"""Static CCM screening, not a converter, PD or thermal simulation."""
import argparse
import json
import math


def screen(*, port_v, limit_a, aux_a, series_mohm, efficiency, out_v, load_w,
           output_mohm, l_uh, f_khz):
    """Port voltage is loaded, before series elements but after the cable.

    Efficiency is measured from IC input to regulated output, excluding both
    series resistances. The auxiliary branch taps the port directly.
    """
    for key, value in locals().copy().items():
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError(f"{key} must be finite")
        if value < 0 or (not value and key not in {"series_mohm", "output_mohm", "aux_a"}):
            raise ValueError(f"invalid {key}")
    if efficiency > 1:
        raise ValueError("efficiency must be a fraction")
    # Solve P=(V-I*R)*I at the lower-current, higher-voltage root.
    def current(v, r, p):
        d = v * v - 4 * r * p
        if d <= 0:
            raise ValueError("requested power has no positive-margin operating point")
        return 2 * p / (v + math.sqrt(d))

    ro = output_mohm / 1000
    ri = series_mohm / 1000
    io = current(out_v, ro, load_w)
    pin = out_v * io / efficiency
    ii = current(port_v, ri, pin)
    vi = port_v - ii * ri
    if vi <= out_v:
        raise ValueError("insufficient input voltage for buck conversion")
    duty = out_v / vi
    ripple = (vi - out_v) * duty * 1000 / (l_uh * f_khz)
    if io <= ripple / 2:
        raise ValueError("CCM approximation invalid at this load")
    return {
        "model": "constant-load-power/CCM/ideal-duty",
        "loadV": out_v - io * ro, "loadA": io, "buckInputV": vi, "buckInputA": ii,
        "portTotalA": ii + aux_a, "portHeadroomA": limit_a - aux_a - ii,
        "inputSeriesLossW": ii * ii * ri, "outputSeriesLossW": io * io * ro,
        "buckLossW": pin - out_v * io, "auxW": port_v * aux_a,
        "idealDuty": duty, "ripplePpA": ripple, "inductorPeakA": io + ripple / 2,
        "inductorValleyA": io - ripple / 2, "inductorRmsA": math.hypot(io, ripple / math.sqrt(12)),
        "inputCapRmsA": math.sqrt(io * io * duty * (1 - duty) + duty * ripple**2 / 12),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("port-v", "limit-a", "aux-a", "series-mohm", "efficiency", "out-v",
                "load-w", "output-mohm", "l-uh", "f-khz"):
        p.add_argument("--" + key, type=float, required=True)
    inputs = vars(p.parse_args())
    try:
        report = screen(**inputs)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps({"assumptions": inputs, "estimate": report}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
