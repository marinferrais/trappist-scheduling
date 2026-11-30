from astropy.coordinates import SkyCoord

from trapsched.finder import closest_approach, field_geometry, make_wcs, nice_length, to_svg


def test_orientation_north_up_east_left():
    c = SkyCoord(120.0, 40.0, unit="deg")
    w = make_wcs(c, 0.5, 800)
    x0, y0 = to_svg(w, c, 800)
    assert abs(x0 - 400) < 1 and abs(y0 - 400) < 1           # centre of the image
    xn, yn = to_svg(w, SkyCoord(120.0, 40.1, unit="deg"), 800)
    xe, ye = to_svg(w, SkyCoord(120.1, 40.0, unit="deg"), 800)
    assert yn < y0 and abs(xn - x0) < 1                        # north is up (smaller SVG y)
    assert xe < x0                                             # east is left


def test_closest_approach_to_segment():
    d, i, f = closest_approach(5.0, 3.0, [0.0, 10.0], [0.0, 0.0])
    assert abs(d - 3.0) < 1e-9 and i == 0 and abs(f - 0.5) < 1e-9
    d, _, f = closest_approach(-4.0, 3.0, [0.0, 10.0], [0.0, 0.0])
    assert abs(d - 5.0) < 1e-9 and f == 0.0                    # beyond the start point


def test_field_size_limits():
    slow = SkyCoord([30.0, 30.001], [10.0, 10.0], unit="deg")    # nearly stationary
    _, field = field_geometry(slow, 22, 120)
    assert abs(field * 60 - 22 * 1.6) < 0.5                    # minimum: 1.6 x FOV
    fast = SkyCoord([30.0, 33.0], [10.0, 10.0], unit="deg")      # 3 degree track
    _, field = field_geometry(fast, 22, 120)
    assert abs(field * 60 - 120) < 1e-6                        # capped


def test_nice_length():
    assert nice_length(4.2) == 5 and nice_length(24) == 30 and nice_length(500) == 60
