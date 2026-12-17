import json
import re
from datetime import datetime
from html import unescape

import numpy as np
from astropy.table import Table

from trapsched.charts import (airmass_altitude, altitude_chart, longterm_chart, night_slice,
                              overview_chart)
from trapsched.site import _moon_cell, _visi_sort_key, slugify
from trapsched.visibility import moon_close_mask, runs


def _tables(n=36):
    times = [f"2026-Nov-30 {18 + i // 6:02d}:{(i % 6) * 10:02d}" for i in range(n)]
    flags = ["*"] * 10 + ["C", "N", "A"] + [""] * (n - 16) + ["A", "N", "*"]
    moon = Table({"datetime_str": times, "solar_presence": flags,
                  "EL": np.linspace(-20, 40, n)})
    eph = Table({"datetime_str": times, "solar_presence": flags,
                 "EL": np.linspace(50, -5, n), "airmass": np.full(n, 1.3),
                 "lunar_illum": np.full(n, 53.0), "lunar_elong": np.full(n, 80.0)})
    return eph, moon


def test_slugify():
    assert slugify("C/2025 K1-B") == "c-2025-k1-b"
    assert slugify("2001 KF54") == "2001-kf54"
    assert slugify("161P") == "161p"


def test_visi_sort_key_orders_by_night():
    # 18:30 (evening) sorts before 00:30 (after midnight)
    assert float(_visi_sort_key("18:30 - 22:00")) < float(_visi_sort_key("00:30 - 04:00"))
    assert _visi_sort_key("-") == ""


def test_airmass_altitude():
    assert abs(airmass_altitude(2.0) - 30.0) < 1e-9
    assert 20.5 < airmass_altitude(2.8) < 21.5


def test_night_slice_pads_one_hour():
    _, moon = _tables()
    sl = night_slice(moon)
    assert sl.start == 10 - 6 and sl.stop == len(moon)


def test_altitude_chart_hover_data():
    eph, moon = _tables()
    win = (datetime(2026, 11, 30, 20, 10), datetime(2026, 11, 30, 23, 0))
    svg = altitude_chart("Lugh", eph, moon, win, 2.8, "alt-test")
    data = json.loads(unescape(re.search(r"data-series='([^']*)'", svg)[1]))
    assert data["name"] == "Lugh" and len(data["x"]) == len(data["alt"]) == len(data["t"])
    assert "observable 20:10–23:00" in svg


def test_overview_chart_sorted_by_start():
    _, moon = _tables()
    rows = [{"name": n, "href": f"targets/{n}.html", "mag": "V 15", "tip": n,
             "win": (datetime(2026, 11, 30, h, 0), datetime(2026, 11, 30, h + 1, 0))}
            for n, h in [("late", 22), ("early", 20)]]
    svg = overview_chart(rows, moon, "ov-test")
    assert svg.index(">early<") < svg.index(">late<")


def _series(svg):
    return json.loads(unescape(re.search(r"data-series='([^']*)'", svg)[1]))


def test_moon_close_mask_needs_moon_up_and_close():
    eph, moon = _tables()
    eph["lunar_elong"][20:30] = 20.0          # close from sample 20 to 29
    moon["EL"][:25] = -10.0                   # Moon below the horizon until sample 24
    mask = moon_close_mask(eph, moon, 2.8, 30)
    assert list(np.flatnonzero(mask)) == list(range(25, 30))
    eph["lunar_illum"][27:] = 10.0            # faint Moon from sample 27
    assert list(np.flatnonzero(moon_close_mask(eph, moon, 2.8, 30, 25))) == [25, 26]
    t = [datetime.strptime(x, "%Y-%b-%d %H:%M") for x in eph["datetime_str"]]
    assert runs(t, mask) == [(t[25], t[29])]


def test_altitude_chart_moon_segments():
    eph, moon = _tables()
    mask = np.zeros(len(eph), bool)
    mask[20:24] = True
    svg = altitude_chart("Lugh", eph, moon, None, 2.8, "alt-test", moon_close=mask)
    assert svg.count('class="target-moon"') == 1
    assert _series(svg)["sep"][0] == 80


def test_overview_chart_moon_segments():
    _, moon = _tables()
    win = (datetime(2026, 11, 30, 20, 0), datetime(2026, 11, 30, 23, 0))
    rows = [{"name": "Lugh", "href": "targets/lugh.html", "mag": "V 15 · ☾ 18°", "tip": "Lugh",
             "win": win, "moon": [(datetime(2026, 11, 30, 21, 0), datetime(2026, 11, 30, 22, 0))]},
            {"name": "other", "href": "targets/other.html", "mag": "V 16", "tip": "other",
             "win": win}]
    svg = overview_chart(rows, moon, "ov-test")
    assert svg.count('class="bar-moon"') == 1


def test_moon_cell_flags_close_bright_moon_only():
    vis = {"moon_min_sep": 30, "moon_min_illum": 25}
    assert "moon-warn" in _moon_cell(" 18° / 85%", vis)
    assert "moon-warn" not in _moon_cell(" 18° /  7%", vis)      # thin crescent
    assert "moon-warn" not in _moon_cell(" 45° / 85%", vis)
    assert "moon-warn" not in _moon_cell("", vis)


def _outlook(n=60):
    from datetime import date, timedelta
    dates = [date(2026, 12, 1) + timedelta(i) for i in range(n)]
    close = np.zeros(n, bool)
    close[10:14] = True
    mag = np.linspace(15, 17, n)
    mag[40:45] = np.nan
    return {"dates": dates, "hours": {"TN": np.linspace(0, 9, n), "TS": np.full(n, 4.0)},
            "moon_close": close, "mag": mag, "mag_name": "V", "alpha": np.linspace(5, 25, n),
            "rate": np.linspace(0.2, 1.4, n), "r": np.full(n, 2.5), "delta": np.linspace(1.6, 1.9, n),
            "moon_elong": np.full(n, 90.0), "moon_illum": np.full(n, 50.0)}


def test_longterm_chart():
    data = _outlook()
    svg = longterm_chart(data, {"TN": "TN", "TS": "TS"}, 30, "lt-test", 2.8, 30,
                         trails={"TN": 1.2, "TS": 1.4}, binning=[1, 2])
    d = _series(svg)
    assert d["trails"] == [["TN", 1.2], ["TS", 1.4]] and d["bins"] == [1, 2]
    assert len(d["alpha"]) == len(d["close"]) == len(d["sites"][0][1]) == 60
    assert d["start"] == "2026-12-01" and sum(d["close"]) == 4
    assert d["rate"][0] == 0.2 and ">Rate (″/min, geocentric)<" in svg
    assert svg.count('class="lt-moon"') == 1                  # one run of Moon nights
    assert svg.count("lt-ink lt-dash") == 1                   # delta
    assert ">tonight<" in svg and ">Dec<" in svg and ">2026<" in svg and ">2027<" in svg
    late = longterm_chart({**data, "dates": [d.replace(day=2) for d in data["dates"][:1]]
                           + data["dates"][1:]}, {"TN": "TN", "TS": "TS"}, 30, "lt-x", 2.8, 30)
    assert ">Dec<" not in late and ">2027<" in late           # partial first month: no label
    # magnitude: gap splits the line, brighter values are drawn higher
    mags = [ln for ln in svg.splitlines() if "lt-line lt-ink\"" in ln][:2]
    assert len(mags) == 2
    first = [tuple(map(float, p.split(","))) for p in re.search(r'points="([^"]*)"', mags[0])[1].split()]
    assert first[0][1] < first[-1][1]                         # V 15 above V 16
    assert "off the chart" not in svg


def test_longterm_mag_axis_capped():
    data = _outlook()
    data["mag"] = np.linspace(17, 35, 60)                     # e.g. high phase angle at approach
    svg = longterm_chart(data, {"TN": "TN", "TS": "TS"}, 30, "lt-test", 2.8, 30)
    assert "fainter than 23.0 off the chart" in svg
    panel = svg[svg.index("V magnitude"):svg.index("Rate (")]
    ticks = [float(v) for v in re.findall(r'text-anchor="end">([\d.]+)<', panel)]
    assert ticks and max(ticks) <= 23 and 'clip-path="url(#lt-test-p1)"' in panel


def test_window_rates_and_exposure_text():
    from trapsched.site import _fmt_exposure, _window_rates
    eph, _ = _tables()
    eph["RA_rate"] = np.linspace(30.0, 60.0, len(eph))
    eph["DEC_rate"] = np.zeros(len(eph))
    t = [datetime.strptime(x, "%Y-%b-%d %H:%M") for x in eph["datetime_str"]]
    lo, hi = _window_rates(eph, (t[10], t[20]))
    assert abs(lo - eph["RA_rate"][10] / 60) < 1e-9 and abs(hi - eph["RA_rate"][20] / 60) < 1e-9
    assert _window_rates(eph, None) is None
    assert _fmt_exposure(89.6) == "90 s" and _fmt_exposure(720) == "12 min"
    assert _fmt_exposure(float("nan")) == ""


def test_exposures_per_site_and_binning():
    from trapsched.site import _exposures
    cfg = {"exposure": {"max_trail_px": 2, "pixel_scale": {"TN": 0.6, "TS": 0.4},
                        "binning": [1, 2]}}
    assert _exposures(0.8, cfg, "TN") == "90 s · 2×2: 180 s"
    assert _exposures(0.8, cfg, "TS") == "60 s · 2×2: 120 s"
    assert _exposures(0.0, cfg, "TN") == ""


def test_moon_warning_only_inside_reported_window():
    from trapsched.site import _moon_close
    eph, moon = _tables()
    eph["lunar_elong"][:] = 10.0
    vis = {"airmass_max": 2.8, "moon_min_sep": 30, "moon_min_illum": 25}
    mask, close, closest, _ = _moon_close(eph, moon, vis, None)
    assert not mask.any() and close == [] and closest is None
    t = [datetime.strptime(x, "%Y-%b-%d %H:%M") for x in eph["datetime_str"]]
    mask, close, closest, _ = _moon_close(eph, moon, vis, (t[20], t[22]))
    assert list(np.flatnonzero(mask)) == [20, 21, 22] and closest == 10.0
