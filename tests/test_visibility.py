import numpy as np
from astropy.table import MaskedColumn, Table

from trapsched.visibility import format_window, window


def _eph(flags, airmass):
    times = [f"2026-Nov-30 {18 + i // 6:02d}:{(i % 6) * 10:02d}" for i in range(len(flags))]
    am = MaskedColumn(np.nan_to_num(airmass, nan=0.0), mask=np.isnan(airmass))
    return Table({"datetime_str": times, "solar_presence": flags, "airmass": am})


def test_window_dark_and_low_airmass():
    flags = ["*", "C", "N", "A", "", "", "", "", "", "", "", "", "", "", "", "A", "N"]
    airmass = np.array([1.5] * len(flags))
    win = window(_eph(flags, airmass), airmass_max=2.8, min_hours=2.0)
    assert format_window(win) == "18:30 - 20:30"


def test_window_below_horizon_is_not_visible():
    flags = [""] * 18
    airmass = np.full(18, np.nan)        # Horizons n.a. when below horizon
    assert window(_eph(flags, airmass)) is None


def test_window_too_short():
    flags = [""] * 18
    airmass = np.array([3.0] * 16 + [2.0, 2.0])
    assert window(_eph(flags, airmass), min_hours=2.0) is None
    assert window(_eph(flags, airmass), min_hours=0.1) is not None
