"""JPL Horizons queries.

One query per target and site covers a whole night (12:00 UT -> 12:00 UT next
day). Visibility, magnitudes and Moon values are all derived from that single
table, which later will also feed the plots and finder charts.
"""

import re
from datetime import date, timedelta

import numpy as np
from astroquery.jplhorizons import Horizons

# 1 RA/Dec, 3 rates, 4 Az/El, 8 airmass, 9 V (asteroids) or Tmag/Nmag (comets),
# 19 r, 20 delta, 24 phase angle, 25 lunar elongation / illumination.
# solar_presence is always returned.
QUANTITIES = "1,3,4,8,9,19,20,24,25"

# Horizons small-body record numbers, e.g. 90004910
RECORD_NUMBER = re.compile(r"^9\d{7}$")


def night_epochs(night: date, step="10m"):
    """Epochs covering the night that starts on `night` (12:00 UT to 12:00 UT)."""
    return {
        "start": f"{night.isoformat()} 12:00",
        "stop": f"{(night + timedelta(1)).isoformat()} 12:00",
        "step": step,
    }


def _ambiguous_latest_record(error_msg):
    """Pick the most recent record from a Horizons 'Ambiguous target' error."""
    records = re.findall(r"(\d{8})\s+(\d{4})\s", error_msg)
    if not records:
        raise ValueError(f"Could not parse ambiguous target error: {error_msg}")
    record_id, epoch = max(records, key=lambda x: int(x[1]))
    print(f"Ambiguous target — using most recent record #{record_id} (epoch {epoch})")
    return record_id


def query(target, location, epochs, comet=False):
    """Query Horizons ephemerides for a small body.

    Comets are resolved with Horizons' closest-apparition rule (CAP; NOFRAG),
    which picks the orbit record valid for the requested epochs. If that
    fails, fall back to the most recent record of an ambiguous name.
    """
    target = str(target)

    if comet and not RECORD_NUMBER.match(target):
        try:
            obj = Horizons(id=target, location=location, epochs=epochs,
                           id_type="designation")
            return obj.ephemerides(quantities=QUANTITIES,
                                   closest_apparition=True, no_fragments=True)
        except Exception as e:  # fall back to the generic small-body path
            print(f"{target}: closest-apparition lookup failed ({str(e).splitlines()[0]}),"
                  " trying small-body lookup")

    try:
        obj = Horizons(id=target, location=location, epochs=epochs,
                       id_type="smallbody")
        return obj.ephemerides(quantities=QUANTITIES)
    except ValueError as e:
        if "Ambiguous target name" not in str(e):
            raise
        record_id = _ambiguous_latest_record(str(e))
        obj = Horizons(id=record_id, location=location, epochs=epochs,
                       id_type="smallbody")
        return obj.ephemerides(quantities=QUANTITIES)


def as_float(col):
    """Masked/n.a. Horizons column -> float ndarray with NaN."""
    return np.ma.filled(np.ma.asarray(col, dtype=float), np.nan)


def row_nearest(eph, jd):
    """Index of the ephemeris row closest to Julian date `jd`."""
    return int(np.argmin(np.abs(as_float(eph["datetime_jd"]) - jd)))


def query_moon(location, epochs):
    """Moon altitude + solar presence (twilight flags) at a site for the night."""
    obj = Horizons(id="301", location=location, epochs=epochs, id_type=None)
    return obj.ephemerides(quantities="4")
