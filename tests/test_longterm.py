from datetime import date

import numpy as np
from astropy.coordinates import get_body
from astropy.table import Table
from astropy.time import Time

from trapsched.longterm import Nights, _interp_radec, altitude, gmst_deg, outlook, separation

SITES = {"TN": {"lat": 31.2062, "lon": -7.8664}, "TS": {"lat": -29.2546, "lon": -70.7394}}


def test_gmst_at_j2000():
    assert abs(gmst_deg(2451545.0) - 280.46061837) < 1e-9


def test_altitude_at_transit():
    jd = 2461386.3
    lat, lon = -29.25, -70.74
    lst = gmst_deg(jd) + lon
    assert abs(altitude(lst, lat, jd, lat, lon) - 90) < 1e-6
    assert abs(altitude(lst, lat + 30, jd, lat, lon) - 60) < 1e-6


def test_separation_and_ra_wrap():
    assert abs(separation(10, 0, 40, 0) - 30) < 1e-9
    ra, dec = _interp_radec(np.array([0.0, 1.0]), np.array([359.0, 1.0]),
                            np.array([0.0, 0.0]), np.array([0.5]))
    assert abs(ra[0] % 360) < 1e-9 or abs(ra[0] - 360) < 1e-9


def _eph(nights, ra, dec, ra_icrf=None, dec_icrf=None):
    days = nights.n + 2
    jd = Time(f"{nights.start.isoformat()}T00:00").jd + np.arange(days)
    return Table({"datetime_jd": jd, "RA_app": ra, "DEC_app": dec,
                  "RA": ra if ra_icrf is None else ra_icrf,
                  "DEC": dec if dec_icrf is None else dec_icrf,
                  "V": 15 + np.arange(days) / 10, "alpha": np.full(days, 10.0),
                  "RA_rate": np.full(days, 30.0), "DEC_rate": np.full(days, -40.0),
                  "r": np.full(days, 2.0), "delta": np.full(days, 1.0),
                  "lunar_elong": np.full(days, 90.0), "lunar_illum": np.full(days, 50.0)})


def test_outlook_values_and_moon():
    nights = Nights(date(2026, 12, 11), 4)
    days = nights.n + 2
    jd = Time(f"{nights.start.isoformat()}T00:00").jd + np.arange(days)
    moon = get_body("moon", Time(jd, format="jd"))

    # target on the Moon: observable nights are exactly the Moon-close nights
    on = outlook(_eph(nights, moon.ra.deg, moon.dec.deg), nights, SITES)
    seen = (on["hours"]["TN"] > 0) | (on["hours"]["TS"] > 0)
    assert seen.any() and list(on["moon_close"]) == list(seen)
    assert all(0 <= h <= 14 for s in SITES for h in on["hours"][s])
    # value of night i: the 00:00 UT row of the next day
    assert np.allclose(on["mag"], 15 + (np.arange(nights.n) + 1) / 10)
    assert np.allclose(on["rate"], 50 / 60)                  # hypot(30, -40) ″/h

    # same sky position (same hours), Moon on the other side of the sky
    far = outlook(_eph(nights, moon.ra.deg, moon.dec.deg, (moon.ra.deg + 180) % 360,
                       -moon.dec.deg), nights, SITES)
    assert not far["moon_close"].any()
    assert np.allclose(far["hours"]["TS"], on["hours"]["TS"])

    # Moon on the target but too faint (fixture: 50% illuminated)
    faint = outlook(_eph(nights, moon.ra.deg, moon.dec.deg), nights, SITES, moon_min_illum=60)
    assert not faint["moon_close"].any()
