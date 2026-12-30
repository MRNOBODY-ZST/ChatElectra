"""Synthetic fixtures, independent of any private board or batch."""
import pytest

from training.tools.pad_exit_check import copper_notches, pad_exit


def test_hidden_turn_and_clear_lead():
    bad = pad_exit([(0, 0), (0, 8), (8, 16)], (30, 20))
    assert bad["point"] == pytest.approx((2, 10))
    assert bad["error_degrees"] == pytest.approx(45)
    good = pad_exit([(0, 0), (0, 12), (0, 16), (8, 24)], (30, 20))
    assert (good["straight"], good["error_degrees"]) == pytest.approx((6, 0))


def test_radius_does_not_require_axis_alignment():
    radial = pad_exit([(0, 0), (10, -10)], (10, 10 + 1e-13), round_pad=True)
    assert radial["error_degrees"] == pytest.approx(0)
    offset = pad_exit([(0, 0), (0, 2.5), (-10, 2.5)], (10, 10), round_pad=True)
    assert offset["error_degrees"] == pytest.approx(30)
    assert pad_exit([(0, 0), (8, 8)], (10, 10))["edge"] == "corner"


def test_corner_contact_and_reversing_outside():
    assert pad_exit([(0, 5), (10, 5)], (10, 10))["edge"] == "corner"
    up = pad_exit([(0, 0), (0, 0), (0, 5), (0, 7), (0, 6)], (10, 10))
    assert up["straight"] == pytest.approx(2)
    assert up["error_degrees"] == 0


def test_small_lip_survives_and_right_angle_is_not_acute():
    ring = [(0, 0), (6, 0), (6, 4), (4.75, 4), (4, 3.25), (4, 4), (0, 4)]
    for winding in (ring, ring[::-1]):
        hit, = copper_notches(winding)
        assert hit[0] == (4, 3.25)
        assert hit[1:] == pytest.approx((45, .75))
    assert not list(copper_notches([(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]))


def test_hole_and_invalid_geometry():
    assert len(list(copper_notches([(0, 0), (4, 0), (2, 3)], hole=True))) == 3
    with pytest.raises(ValueError):
        pad_exit([(0, 0), (1, 2)], (12, 12))
    with pytest.raises(ValueError):
        pad_exit([(0, 0), (5, 8)], (12, 14), round_pad=True)
    with pytest.raises(ValueError):
        list(copper_notches([(0, 1), (2, 3), (4, 5)]))
