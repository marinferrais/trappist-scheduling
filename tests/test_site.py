import json
import re
from datetime import datetime
from html import unescape

import numpy as np
from astropy.table import Table

from trapsched.charts import airmass_altitude, altitude_chart, night_slice, overview_chart
from trapsched.site import _visi_sort_key, slugify


def _tables(n=36):
    times = [f"2026-Nov-30 {18 + i // 6:02d}:{(i % 6) * 10:02d}" for i in range(n)]
    flags = ["*"] * 10 + ["C", "N", "A"] + [""] * (n - 16) + ["A", "N", "*"]
    moon = Table({"datetime_str": times, "solar_presence": flags,
                  "EL": np.linspace(-20, 40, n)})
    eph = Table({"datetime_str": times, "solar_presence": flags,
                 "EL": np.linspace(50, -5, n), "airmass": np.full(n, 1.3),
                 "lunar_illum": np.full(n, 53.0)})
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
