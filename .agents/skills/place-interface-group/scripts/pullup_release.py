"""Estimate receiver rise after high-Z release. Pull-up on the receiver, series R to remote C.
Both capacitances start at 0 V. Ideal supply, no leakage or driver, lumped linear elements.
"""
import argparse
import json
import math


def estimate(*, supply_v, low_v, high_v, pull_ohm, input_pf, series_ohm, remote_pf):
    values = locals().copy()
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values()):
        raise ValueError("all inputs must be finite numbers")
    if not 0 < low_v < high_v < supply_v:
        raise ValueError("require 0 < low_v < high_v < supply_v")
    if min(pull_ohm, input_pf) <= 0 or min(series_ohm, remote_pf) < 0:
        raise ValueError("positive pull_ohm and input_pf, nonnegative series_ohm and remote_pf required")
    # Ohms times pF give ps. Rates below are per ns.
    if not series_ohm or not remote_pf:
        slow = fast = 1000 / (pull_ohm * (input_pf + remote_pf))
        weight = 0.0
    else:
        # Normalized voltage deficits obey u' = -(a+b)u + bv, v' = c(u-v).
        # Use the product of the roots for the slower mode to avoid cancellation.
        a = 1000 / (pull_ohm * input_pf)
        b = 1000 / (series_ohm * input_pf)
        c = 1000 / (series_ohm * remote_pf)
        split = math.hypot(a + b - c, 2 * math.sqrt(b) * math.sqrt(c))
        fast = (a + b + c + split) / 2
        slow = (a / fast) * c
        weight = (a - slow) / split
    if not (0 < slow <= fast < math.inf and 0 <= weight < 1):
        raise ValueError("unresolved RC modes, check input scale")

    def crossing(fraction):
        # The slower exponential alone bounds the crossing time from above.
        left, right = 0.0, -math.log1p(-fraction) / slow
        for _ in range(80):
            t = (left + right) / 2
            rise = -(1 - weight) * math.expm1(-slow * t) - weight * math.expm1(-fast * t)
            if rise < fraction:
                left = t
            else:
                right = t
        if not 0 < t < math.inf or not math.isclose(rise, fraction, rel_tol=1e-10):
            raise ValueError("unresolved crossing, check input scale")
        return t

    lo = crossing(low_v / supply_v)
    hi = crossing(high_v / supply_v)
    rise_time = crossing(.9) - crossing(.1)
    mean = (hi - lo) / (high_v - low_v)
    if not (0 < lo < hi and 0 < mean < math.inf and rise_time > 0):
        raise ValueError("unresolved interval, check input scale")
    return dict(status="estimate", inputs=values, low_crossing_ns=lo, high_crossing_ns=hi,
                rise_10_90_ns=rise_time, mean_ns_per_v=mean)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for opt, help_text in [
        ("supply-v", "fixed pull-up supply, V"), ("low-v", "lower crossing, V"),
        ("high-v", "upper crossing, V"), ("pull-ohm", "receiver pull-up resistance, ohms"),
        ("input-pf", "local capacitance at receiver including input, pF"),
        ("series-ohm", "series resistance to interface, ohms (0 joins nodes)"),
        ("remote-pf", "interface-side capacitance, pF (0 omits branch)"),
    ]:
        p.add_argument("--" + opt, type=float, required=True, help=help_text)
    try:
        print(json.dumps(estimate(**vars(p.parse_args(argv))), allow_nan=False))
    except (ValueError, ArithmeticError) as exc:
        print(json.dumps(dict(status="review", reason=str(exc))))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
