"""Certified chord approximation of an endpoint/signed-sweep circular arc.

Coordinates, tolerance, and the returned error are in caller-supplied integer
grid units. A positive sweep is counterclockwise in Cartesian coordinates.
All bounds use integer arithmetic; Python binary floats at the input boundary
are interpreted as their exact binary64 values.
"""
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from math import isfinite, isqrt


# An interval (lo, hi) encloses every value between lo/Q and hi/Q. This is
# internal fractional precision in grid units, independent of the PCB grid.
Q = 1 << 192
MAX_CHORDS = 8192
MAX_DEPTH = 32


def ceil_div(a, b):
    return -(-a // b)


def ceil_sqrt(n):
    root = isqrt(n)
    return root if root*root == n else root + 1


def atan_reciprocal(k):
    """atan(1/k) from its alternating series with a first-omitted-term bound."""
    lo = hi = 0
    power = k
    i = 0
    while True:
        denominator = (2*i + 1) * power
        term_lo, term_hi = Q // denominator, ceil_div(Q, denominator)
        if term_hi <= 1:
            return lo - term_hi, hi + term_hi
        if i % 2:
            lo -= term_hi
            hi -= term_lo
        else:
            lo += term_lo
            hi += term_hi
        power *= k*k
        i += 1


def pi_bounds():
    # Machin's identity: pi = 16 atan(1/5) - 4 atan(1/239).
    a, b = atan_reciprocal(5), atan_reciprocal(239)
    return 16*a[0] - 4*b[1], 16*a[1] - 4*b[0]


PI = pi_bounds()


def sin_of_quarter_sweep(degrees):
    """Enclose sin(pi * degrees / 720) for 0 < degrees < 360."""
    den = degrees.denominator * 720
    xlo = PI[0] * degrees.numerator // den
    xhi = ceil_div(PI[1] * degrees.numerator, den)
    lo = term_lo = xlo
    hi = term_hi = xhi
    # For x <= pi/2, x^(2k+1)/(2k+1)! decreases from its first term.
    # Outward rounding encloses the exact term and its alternating partial sum.
    for k in range(1, 101):
        divisor = Q*Q * (2*k) * (2*k+1)
        term_lo = term_lo*xlo*xlo // divisor
        term_hi = ceil_div(term_hi*xhi*xhi, divisor)
        if term_hi <= 1:
            return max(0, lo-term_hi), min(Q, hi+term_hi)
        if k % 2:
            lo -= term_hi
            hi -= term_lo
        else:
            lo += term_lo
            hi += term_hi
    raise ValueError("arc-trigonometric-precision-budget")


@lru_cache(maxsize=2048)
def quarter_tangent(sweep):
    # Evaluate cos(x) as sin(pi/2 - x). Subtraction of two nearly equal
    # cosines would otherwise lose precision on arcs close to a full turn.
    sine, cosine = sin_of_quarter_sweep(sweep), sin_of_quarter_sweep(360 - sweep)
    if cosine[0] <= 0:
        raise ValueError("arc-near-full-turn-beyond-certified-precision")
    return sine[0]*Q // cosine[1], ceil_div(sine[1]*Q, cosine[0])


def half_bulge(t):
    # tan(x/2) = t/(1+sqrt(1+t^2)), increasing for t >= 0.
    lo, hi = t
    return lo*Q // (Q+ceil_sqrt(Q*Q+lo*lo)), ceil_div(hi*Q, Q+isqrt(Q*Q+hi*hi))


def difference(x, y):
    return x[0] - y[1], x[1] - y[0]


def product(x, y):
    values = [a*b for a in x for b in y]
    return min(values) // Q, ceil_div(max(values), Q)


def arc_midpoint(a, b, signed_bulge):
    # At the midpoint of the signed sweep the true circle point is
    # (a+b)/2 + rotateClockwise(b-a)*tan(sweep/4)/2.
    dx, dy = difference(b[0], a[0]), difference(b[1], a[1])
    ox, oy = product(dy, signed_bulge), product(dx, signed_bulge)
    return ((a[0][0]+b[0][0]+ox[0]) // 2, ceil_div(a[0][1]+b[0][1]+ox[1], 2)), (
        (a[1][0]+b[1][0]-oy[1]) // 2, ceil_div(a[1][1]+b[1][1]-oy[0], 2))


def rounded_vertex(point):
    rounded = tuple((lo + hi + Q) // (2*Q) for lo, hi in point)
    radii = [max(abs(coord*Q - bound) for bound in iv) for coord, iv in zip(rounded, point)]
    return rounded, ceil_sqrt(radii[0]**2 + radii[1]**2)


def exact_sweep(value):
    if type(value) not in (float, int, Fraction, Decimal):
        raise ValueError("invalid-arc-sweep")
    if isinstance(value, float) and not isfinite(value):
        raise ValueError("invalid-arc-sweep")
    if isinstance(value, Decimal):
        if not value.is_finite() or abs(value.as_tuple().exponent) > 512 or len(value.as_tuple().digits) > 512:
            raise ValueError("invalid-arc-sweep")
    angle = Fraction(value)
    if angle == 0 or abs(angle) >= 360 or angle.denominator.bit_length() > 2048:
        raise ValueError("invalid-arc-sweep")
    return angle


def flatten_arc(a, b, sweep, grid_tolerance):
    """Return (ordered integer vertices including a and b, upper error in grid units).

    For each subarc at most 180 degrees, perpendicular projection onto its
    chord progresses monotonically from one endpoint to the other. The largest
    deviation is its sagitta, chord_length * abs(tan(sweep/4))/2. Interpolating
    along the rounded chord adds at most its larger endpoint rounding error.
    Thus corresponding points throughout each subarc differ by no more than
    the returned bound in either direction. This does not imply that distinct
    contours stay disjoint under approximation.
    """
    if any(not isinstance(p, (tuple, list)) or len(p) != 2 or
           any(type(v) is not int or v.bit_length() > 192 for v in p) for p in (a, b)):
        raise ValueError("invalid-arc-integer-point")
    if tuple(a) == tuple(b) or type(grid_tolerance) is not int or grid_tolerance < 1:
        raise ValueError("invalid-arc-endpoints-or-tolerance")
    angle = exact_sweep(sweep)
    bulges = [quarter_tangent(abs(angle))]
    a, b = tuple(a), tuple(b)
    start = ((0, 0), (0, 0))
    dx, dy = (b[0]-a[0])*Q, (b[1]-a[1])*Q
    end = ((dx, dx), (dy, dy))
    stack = [(start, end, 0)]
    points = [a]
    max_error = chord_count = 0
    while stack:
        left, right, depth = stack.pop()
        t = bulges[depth]
        lengths = [max(map(abs, difference(y, x))) for x, y in zip(left, right)]
        chord_hi = ceil_sqrt(lengths[0]**2 + lengths[1]**2)
        sagitta_hi = ceil_div(chord_hi*t[1], 2*Q)
        _, left_error = rounded_vertex(left)
        point, right_error = rounded_vertex(right)
        error = sagitta_hi + max(left_error, right_error)
        if (depth > 0 or abs(angle) <= 180) and error <= grid_tolerance*Q:
            absolute = point[0]+a[0], point[1]+a[1]
            if absolute != points[-1]:
                points.append(absolute)
            chord_count += 1
            max_error = max(max_error, error)
            continue
        # Every pending subarc requires at least one output chord, even when
        # two consecutive rounded vertices coincide. Cap total work, not just
        # the number of distinct points eventually emitted.
        if depth >= MAX_DEPTH or chord_count + len(stack) + 2 > MAX_CHORDS:
            raise ValueError("arc-subdivision-budget-exhausted")
        signed_t = t if angle > 0 else (-t[1], -t[0])
        mid = arc_midpoint(left, right, signed_t)
        if len(bulges) == depth + 1:
            bulges.append(half_bulge(t))
        stack.append((mid, right, depth+1))
        stack.append((left, mid, depth+1))
    return points, ceil_div(max_error, Q)
