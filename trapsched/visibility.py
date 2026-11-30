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


def format_window(win):
    """'HH:MM - HH:MM' (UT) or '-' when not observable."""
    if win is None:
        return "-"
    return f"{win[0]:%H:%M} - {win[1]:%H:%M}"
