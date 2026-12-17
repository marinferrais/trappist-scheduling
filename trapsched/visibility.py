"""Visibility windows from a night ephemeris table."""

from datetime import datetime

import numpy as np

from .ephem import as_float

# Horizons solar_presence flags: '*' daylight, 'C' civil, 'N' nautical,
# 'A' astronomical twilight, '' dark. Observable = astronomical twilight or dark.
NOT_DARK = {"*", "C", "N"}


def observable_mask(eph, airmass_max=2.8):
    airmass = as_float(eph["airmass"])
    airmass = np.where(np.isnan(airmass), np.inf, airmass)  # below horizon -> n.a.
    dark = np.array([str(s).strip() not in NOT_DARK for s in eph["solar_presence"]])
    return dark & (airmass < airmass_max)


def window(eph, airmass_max=2.8, min_hours=2.0):
    """First and last observable epoch (datetime UT), or None.

    Like the original script, this is the span from the first to the last
    observable epoch (gaps in between are not split).
    """
    mask = observable_mask(eph, airmass_max)
    if not mask.any():
        return None
    times = [datetime.strptime(s, "%Y-%b-%d %H:%M")
             for s in np.asarray(eph["datetime_str"])[mask]]
    t1, t2 = times[0], times[-1]
    if (t2 - t1).total_seconds() / 3600 < min_hours:
        return None
    return t1, t2


def moon_close_mask(eph, moon, airmass_max=2.8, min_sep=30.0, min_illum=0.0):
    """Observable samples with the Moon above the horizon, closer than `min_sep` deg
    and at least `min_illum` % illuminated.

    `moon` is the Moon ephemeris for the same site and epochs (query_moon).
    """
    moon_el = dict(zip(map(str, moon["datetime_str"]), as_float(moon["EL"])))
    moon_up = np.array([moon_el.get(str(t), np.nan) > 0 for t in eph["datetime_str"]])
    sep = as_float(eph["lunar_elong"])
    bright = as_float(eph["lunar_illum"]) >= min_illum
    return observable_mask(eph, airmass_max) & moon_up & (sep < min_sep) & bright


def true_runs(mask):
    """[(start, stop)] slices of consecutive True values."""
    out, start = [], None
    for i, m in enumerate(list(mask) + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append((start, i))
            start = None
    return out


def runs(times, mask):
    """[(first, last)] time of each run of consecutive True values."""
    return [(times[i], times[j - 1]) for i, j in true_runs(mask)]


def rates(eph):
    """Total sky motion ("/min) of each row: hypot(dRA*cos(Dec), dDec), Horizons in "/h."""
    return np.hypot(as_float(eph["RA_rate"]), as_float(eph["DEC_rate"])) / 60


def max_exposure(rate, pixel_scale, max_trail_px):
    """Longest exposure (s) keeping the trail within max_trail_px at `rate` ("/min)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.asarray(rate, float) > 0,
                        60 * max_trail_px * pixel_scale / np.asarray(rate, float), np.nan)


def format_window(win):
    """'HH:MM - HH:MM' (UT) or '-' when not observable."""
    if win is None:
        return "-"
    return f"{win[0]:%H:%M} - {win[1]:%H:%M}"
