"""Long-term outlook for a target page: one value per night over months.

One geocentric Horizons query per target (one row per day at 00:00 UT) gives
magnitude, phase angle, distances and the target position. Observable hours
per night at each site are computed here from that position, on a 10-minute
grid, against the Sun and the Moon from astropy. Asking Horizons for each site
at 10-minute steps over a year would be ~100 times more data.

Accuracy is that of a planning plot: positions are interpolated between daily
rows and geocentric (topocentric parallax is ignored), airmass is sec(z).
"""

import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
from astropy.coordinates import get_body, get_sun
from astropy.time import Time

from . import ephem
from .charts import airmass_altitude
from .ephem import as_float

# 1 astrometric RA/Dec (Moon separation), 2 apparent RA/Dec (altitude), 3 rates,
# 9 magnitude, 19 r, 20 delta, 24 phase angle, 25 lunar elongation/illumination
QUANTITIES = "1,2,3,9,19,20,24,25"
SAMPLES = 144          # per night, 12:00 -> 12:00 UT, 10-minute steps
SUN_MAX_ALT = -12.0    # astronomical twilight or darker, as for tonight's windows


def gmst_deg(jd):
    """Greenwich mean sidereal time (deg) at UT Julian date `jd` (UTC ~ UT1)."""
    d = jd - 2451545.0
    t = d / 36525
    return (280.46061837 + 360.98564736629 * d + 0.000387933 * t * t) % 360


def altitude(ra, dec, jd, lat, lon):
    """Altitude (deg) of RA/Dec (deg, of date) at `jd` from latitude/longitude (deg, east +)."""
    h = np.radians(gmst_deg(jd) + lon - ra)
    lat, dec = np.radians(lat), np.radians(dec)
    s = np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(h)
    return np.degrees(np.arcsin(np.clip(s, -1, 1)))


def separation(ra1, dec1, ra2, dec2):
    """Angular distance (deg) between two positions (deg)."""
    ra1, dec1, ra2, dec2 = map(np.radians, (ra1, dec1, ra2, dec2))
    c = np.sin(dec1) * np.sin(dec2) + np.cos(dec1) * np.cos(dec2) * np.cos(ra1 - ra2)
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


def _interp_radec(jd_from, ra, dec, jd_to):
    """Interpolate RA/Dec (deg) to new epochs, across the 0/360° RA wrap."""
    ra = np.degrees(np.unwrap(np.radians(ra)))
    return np.interp(jd_to, jd_from, ra) % 360, np.interp(jd_to, jd_from, dec)


class Nights:
    """10-minute time grid for `n` nights from `start`, with the Sun and Moon on it.

    Night i starts at 12:00 UT on start + i days, like the nightly ephemerides.
    The Sun and Moon are computed hourly and interpolated (the Moon moves
    ~0.5°/h, so the error is well below an arcminute).
    """

    def __init__(self, start: date, n: int):
        self.start, self.n = start, n
        self.dates = [start + timedelta(i) for i in range(n)]
        jd0 = Time(f"{start.isoformat()}T12:00", scale="utc").jd
        self.jd = jd0 + np.arange(n)[:, None] + np.arange(SAMPLES)[None, :] / SAMPLES
        hourly = jd0 + np.arange(n * 24 + 1) / 24
        t = Time(hourly, format="jd", scale="utc")
        sun, moon = get_sun(t), get_body("moon", t)
        self.sun = _interp_radec(hourly, sun.ra.deg, sun.dec.deg, self.jd)
        self.moon = _interp_radec(hourly, moon.ra.deg, moon.dec.deg, self.jd)
        self._sites = {}

    def site(self, lat, lon):
        """(Sun altitude, Moon altitude) on the grid at a site, cached."""
        if (lat, lon) not in self._sites:
            self._sites[lat, lon] = (altitude(*self.sun, self.jd, lat, lon),
                                     altitude(*self.moon, self.jd, lat, lon))
        return self._sites[lat, lon]


def query(hid, comet, nights):
    """Geocentric daily ephemeris bracketing the whole grid (00:00 UT rows)."""
    epochs = {"start": nights.start.isoformat(),
              "stop": (nights.start + timedelta(nights.n + 1)).isoformat(),
              "step": "1d"}
    return ephem.query(hid, "500", epochs, comet=comet, quantities=QUANTITIES)


def outlook(eph, nights, sites, airmass_max=2.8, moon_min_sep=30.0, moon_min_illum=0.0):
    """Per-night values for the long-term chart.

    sites: {name: {"lat": deg, "lon": deg east}}. Returns a dict of arrays with
    one value per night: hours[site], moon_close (observable at some site with
    the Moon up, closer than moon_min_sep and at least moon_min_illum %
    illuminated), and mag, alpha, r, delta, moon_elong, moon_illum at 00:00 UT
    in the middle of the night, and rate: geocentric sky motion ("/min) at
    that time (the topocentric rate of a near-Earth object varies through the
    night with the diurnal parallax).
    """
    jd = as_float(eph["datetime_jd"])
    app = _interp_radec(jd, as_float(eph["RA_app"]), as_float(eph["DEC_app"]), nights.jd)
    icrf = _interp_radec(jd, as_float(eph["RA"]), as_float(eph["DEC"]), nights.jd)
    sep = separation(*icrf, *nights.moon)
    alt_min = airmass_altitude(airmass_max)

    # 00:00 UT row of day start + i + 1 = middle of night i
    mid = nights.jd[:, 0] + 0.5
    idx = np.clip(np.searchsorted(jd, mid - 1e-3), 0, len(jd) - 1)
    ok = np.abs(jd[idx] - mid) < 1e-3

    def col(*names):
        for c in names:
            if c in eph.colnames:
                return np.where(ok, as_float(eph[c])[idx], np.nan)
        return np.full(nights.n, np.nan)

    illum = col("lunar_illum")
    bright = np.nan_to_num(illum, nan=100.0) >= moon_min_illum   # unknown: assume bright

    hours, close = {}, np.zeros(nights.n, bool)
    for name, s in sites.items():
        sun_alt, moon_alt = nights.site(s["lat"], s["lon"])
        obs = (altitude(*app, nights.jd, s["lat"], s["lon"]) > alt_min) & (sun_alt < SUN_MAX_ALT)
        hours[name] = obs.sum(axis=1) * 24 / SAMPLES
        close |= (obs & (moon_alt > 0) & (sep < moon_min_sep)).any(axis=1) & bright

    mag_name = "V" if "V" in eph.colnames else "T"
    return {"dates": nights.dates, "hours": hours, "moon_close": close,
            "mag": col("V", "Tmag"), "mag_name": mag_name, "alpha": col("alpha"),
            "rate": np.hypot(col("RA_rate"), col("DEC_rate")) / 60,
            "r": col("r"), "delta": col("delta"),
            "moon_elong": col("lunar_elong"), "moon_illum": illum}


def build_all(tasks, cfg, night):
    """Outlooks for all tasks [{"slug", "name", "hid", "comet"}], in parallel.

    Returns {slug: outlook dict, or an error message (str)}.
    """
    lt, vis = cfg["long_term"], cfg["visibility"]
    nights = Nights(night - timedelta(lt["days_before"]), lt["days_before"] + lt["days_after"] + 1)

    def one(task):
        try:
            eph = query(task["hid"], task["comet"], nights)
            return outlook(eph, nights, cfg["sites"], vis["airmass_max"], vis["moon_min_sep"],
                           vis["moon_min_illum"])
        except Exception as e:
            print(f"Long-term ephemeris failed for {task['name']}: {e}")
            traceback.print_exc()
            return str(e).splitlines()[0][:100] if str(e) else type(e).__name__

    with ThreadPoolExecutor(max_workers=lt["workers"]) as pool:
        results = list(pool.map(one, tasks))
    return {t["slug"]: r for t, r in zip(tasks, results)}
