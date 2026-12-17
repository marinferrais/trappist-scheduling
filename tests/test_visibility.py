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


def test_horizons_retry_on_busy(monkeypatch):
    import requests

    from trapsched import ephem

    def http_error(code):
        response = requests.Response()
        response.status_code = code
        return requests.HTTPError(f"{code} Server Error", response=response)

    class Obj:
        calls = 0

        def ephemerides(self, **kw):
            Obj.calls += 1
            if Obj.calls < 3:
                raise http_error(503)
            return "table"

    monkeypatch.setattr(ephem.time, "sleep", lambda s: None)
    assert ephem._ephemerides(Obj()) == "table" and Obj.calls == 3
    assert ephem.transient(requests.ConnectionError())
    assert not ephem.transient(http_error(400)) and not ephem.transient(ValueError("Ambiguous"))


def test_max_exposure():
    import numpy as np
    from astropy.table import Table

    from trapsched.visibility import max_exposure, rates
    assert abs(float(max_exposure(0.8, 0.6, 2)) - 90) < 1e-9      # 1.2" at 0.8"/min
    assert np.isnan(max_exposure(0.0, 0.6, 2))
    eph = Table({"RA_rate": [30.0], "DEC_rate": [-40.0]})          # "/h
    assert abs(rates(eph)[0] - 50 / 60) < 1e-12
