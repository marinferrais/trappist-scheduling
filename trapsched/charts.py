"""Inline SVG charts for the static site.

Colours are CSS classes resolved by site.css tokens, so the charts follow the
viewer's light/dark setting. Times are UT; the x range is the night at that
site (end of daylight to start of daylight, padded by one hour).
"""

import json
import math
from datetime import datetime, timedelta
from html import escape

import numpy as np

from .ephem import as_float
from .visibility import true_runs

SKY_CLASS = {"*": "sky-day", "C": "sky-civil", "N": "sky-naut", "A": "sky-astro", "": "sky-night"}
STEP = timedelta(minutes=10)


def parse_times(eph):
    return [datetime.strptime(str(s), "%Y-%b-%d %H:%M") for s in eph["datetime_str"]]


def sky_flags(eph):
    return [str(f).strip() for f in eph["solar_presence"]]


def night_slice(moon, pad=6):
    """Rows from one hour before the end of daylight to one hour after it starts again."""
    flags = sky_flags(moon)
    dark = [i for i, f in enumerate(flags) if f != "*"]
    if not dark:
        return slice(0, len(flags))
    return slice(max(dark[0] - pad, 0), min(dark[-1] + pad + 1, len(flags)))


def airmass_altitude(airmass):
    """Altitude (deg) of a given airmass, plane-parallel approximation."""
    return 90 - math.degrees(math.acos(1 / airmass))


class Frame:
    """Maps (time, value) to SVG coordinates."""

    def __init__(self, t0, t1, width, height, left, right, top, bottom, vmin=0, vmax=90):
        self.t0, self.t1 = t0, t1
        self.W, self.H = width, height
        self.L, self.R, self.T, self.B = left, width - right, top, height - bottom
        self.vmin, self.vmax = vmin, vmax

    def x(self, t):
        f = (t - self.t0).total_seconds() / (self.t1 - self.t0).total_seconds()
        return self.L + f * (self.R - self.L)

    def y(self, v):
        return self.B - (v - self.vmin) / (self.vmax - self.vmin) * (self.B - self.T)


def _sky_rects(fr, times, flags, y0, y1):
    """Background bands for day / civil / nautical / astronomical twilight / night."""
    out, start = [], 0
    for i in range(1, len(flags) + 1):
        if i == len(flags) or flags[i] != flags[start]:
            xa = max(fr.x(times[start] - STEP / 2), fr.L)
            xb = min(fr.x(times[i - 1] + STEP / 2), fr.R)
            out.append(f'<rect class="{SKY_CLASS.get(flags[start], "sky-night")}" '
                       f'x="{xa:.1f}" y="{y0:.1f}" width="{xb - xa:.1f}" height="{y1 - y0:.1f}"/>')
            start = i
    return out


def _time_ticks(fr, y, label_y, every_h=2):
    out = []
    t = fr.t0.replace(minute=0)
    if t < fr.t0:
        t += timedelta(hours=1)
    while t <= fr.t1:
        if t.hour % every_h == 0:
            x = fr.x(t)
            out.append(f'<line class="tick" x1="{x:.1f}" x2="{x:.1f}" y1="{y}" y2="{y + 4}"/>')
            out.append(f'<text class="axis-label" x="{x:.1f}" y="{label_y}" '
                       f'text-anchor="middle">{t:%H}h</text>')
        t += timedelta(hours=1)
    return out


def _polyline(fr, times, values, cls):
    pts = " ".join(f"{fr.x(t):.1f},{fr.y(v):.1f}"
                   for t, v in zip(times, values) if np.isfinite(v))
    return f'<polyline class="{cls}" points="{pts}"/>'


def altitude_chart(name, eph, moon, win, airmass_max, chart_id, moon_close=None):
    """Altitude of the target and the Moon over the night at one site.

    moon_close: boolean per ephemeris row (visibility.moon_close_mask); those
    parts of the target curve are drawn in the warning colour.
    """
    sl = night_slice(moon)
    times = parse_times(moon)[sl]
    flags = sky_flags(moon)[sl]
    moon_alt = as_float(moon["EL"])[sl]
    alt = as_float(eph["EL"])[sl]
    airmass = as_float(eph["airmass"])[sl]
    illum = float(np.nanmedian(as_float(eph["lunar_illum"])))
    sep = as_float(eph["lunar_elong"])[sl]

    fr = Frame(times[0] - STEP / 2, times[-1] + STEP / 2, 720, 300, 92, 16, 22, 30)
    clip = f"clip-{chart_id}"
    s = [f'<svg class="chart alt" id="{chart_id}" viewBox="0 0 {fr.W} {fr.H}" role="img" '
         f'aria-label="Altitude of {escape(name)} and the Moon during the night, UT">',
         f'<defs><clipPath id="{clip}"><rect x="{fr.L}" y="{fr.T}" '
         f'width="{fr.R - fr.L}" height="{fr.B - fr.T}"/></clipPath></defs>']
    s += _sky_rects(fr, times, flags, fr.T, fr.B)

    if win is not None:
        xa, xb = fr.x(win[0]), fr.x(win[1])
        s.append(f'<rect class="win" x="{xa:.1f}" y="{fr.T}" width="{xb - xa:.1f}" '
                 f'height="{fr.B - fr.T}"/>')
        s.append(f'<text class="win-label" x="{(xa + xb) / 2:.1f}" y="{fr.T - 7}" '
                 f'text-anchor="middle">observable {win[0]:%H:%M}–{win[1]:%H:%M}</text>')

    for v, lab in [(30, "30° · X 2.0"), (60, "60° · X 1.15"), (90, "90°")]:
        y = fr.y(v)
        s.append(f'<line class="grid" x1="{fr.L}" x2="{fr.R}" y1="{y:.1f}" y2="{y:.1f}"/>')
        s.append(f'<text class="axis-label" x="{fr.L - 6}" y="{y + 4:.1f}" '
                 f'text-anchor="end">{lab}</text>')
    y_lim = fr.y(airmass_altitude(airmass_max))
    s.append(f'<line class="limit" x1="{fr.L}" x2="{fr.R}" y1="{y_lim:.1f}" y2="{y_lim:.1f}"/>')
    s.append(f'<text class="axis-label" x="{fr.L - 6}" y="{y_lim + 4:.1f}" '
             f'text-anchor="end">X {airmass_max}</text>')
    s.append(f'<line class="baseline" x1="{fr.L}" x2="{fr.R}" y1="{fr.B}" y2="{fr.B}"/>')
    s.append(f'<text class="axis-label" x="{fr.L - 6}" y="{fr.B + 4}" text-anchor="end">0°</text>')
    s += _time_ticks(fr, fr.B, fr.B + 18)
    s.append(f'<text class="axis-label" x="{fr.L - 6}" y="{fr.B + 18}" text-anchor="end">UT</text>')

    s.append(f'<g clip-path="url(#{clip})">')
    s.append(_polyline(fr, times, moon_alt, "moon"))
    s.append(_polyline(fr, times, alt, "target"))
    if moon_close is not None:
        close = np.asarray(moon_close)[sl]
        s += [_polyline(fr, times[i:j], alt[i:j], "target-moon") for i, j in true_runs(close)]
    s.append("</g>")

    # direct labels at each curve's highest point; Moon label goes below if they collide
    labels = []
    for vals, text, cls in [(alt, name, "label-target"), (moon_alt, f"Moon {illum:.0f}%", "label-moon")]:
        if np.isfinite(vals).any() and np.nanmax(vals) > 0:
            i = int(np.nanargmax(vals))
            x = min(max(fr.x(times[i]), fr.L + 40), fr.R - 40)
            y = fr.y(vals[i]) - 8
            if labels and abs(labels[0][0] - x) < 90 and abs(labels[0][1] - y) < 16:
                y += 28
            labels.append((x, max(y, fr.T + 12)))
            s.append(f'<text class="{cls}" x="{x:.1f}" y="{labels[-1][1]:.1f}" '
                     f'text-anchor="middle">{escape(text)}</text>')

    # hover layer (site.js): crosshair + per-sample values
    s.append(f'<line class="cross" x1="0" x2="0" y1="{fr.T}" y2="{fr.B}" style="display:none"/>')
    s.append(f'<rect class="hit" x="{fr.L}" y="{fr.T}" width="{fr.R - fr.L}" height="{fr.B - fr.T}"/>')
    s.append("</svg>")

    def r(v, n=0):
        return None if not np.isfinite(v) else round(float(v), n)

    data = {"w": fr.W, "name": name,
            "x": [round(fr.x(t), 1) for t in times],
            "t": [f"{t:%H:%M}" for t in times],
            "alt": [r(v) for v in alt], "am": [r(v, 2) for v in airmass],
            "moon": [r(v) for v in moon_alt], "sep": [r(v) for v in sep]}
    svg = "\n".join(s)
    return svg.replace('<svg class="chart alt"',
                       f"<svg data-series='{escape(json.dumps(data), quote=True)}' class=\"chart alt\"", 1)


def overview_chart(rows, moon, chart_id):
    """Observable window of each target at one site.

    rows: list of dicts with name, href, win (t1, t2), mag (str), tip (str), and
    moon: [(t1, t2)] parts of the window with the Moon up and close (drawn in
    the warning colour).
    """
    sl = night_slice(moon)
    times = parse_times(moon)[sl]
    flags = sky_flags(moon)[sl]
    rows = sorted(rows, key=lambda r: r["win"][0])
    row_h, top, bottom = 24, 30, 10
    height = top + row_h * len(rows) + bottom
    fr = Frame(times[0] - STEP / 2, times[-1] + STEP / 2, 720, height, 150, 104, top, bottom)

    s = [f'<svg class="chart overview" id="{chart_id}" viewBox="0 0 {fr.W} {fr.H}" role="img" '
         f'aria-label="Observable windows tonight, UT">']
    s += _sky_rects(fr, times, flags, fr.T, fr.B)
    s += _time_ticks(fr, fr.T - 4, fr.T - 10)
    s.append(f'<text class="axis-label" x="{fr.L - 8}" y="{fr.T - 10}" text-anchor="end">UT</text>')
    for k, row in enumerate(rows):
        y = fr.T + k * row_h + row_h / 2
        xa, xb = fr.x(row["win"][0]), fr.x(row["win"][1])
        s.append(f'<g class="row"><title>{escape(row["tip"])}</title>')
        s.append(f'<rect class="row-hit" x="0" y="{y - row_h / 2:.1f}" width="{fr.W}" height="{row_h}"/>')
        s.append(f'<a href="{escape(row["href"])}"><text class="row-label" x="{fr.L - 8}" '
                 f'y="{y + 4:.1f}" text-anchor="end">{escape(row["name"])}</text></a>')
        s.append(f'<rect class="bar" x="{xa:.1f}" y="{y - 5:.1f}" width="{max(xb - xa, 4):.1f}" '
                 f'height="10" rx="4"/>')
        for t1, t2 in row.get("moon", []):
            ma = max(fr.x(t1 - STEP / 2), xa)
            mb = min(fr.x(t2 + STEP / 2), xa + max(xb - xa, 4))
            s.append(f'<rect class="bar-moon" x="{ma:.1f}" y="{y - 5:.1f}" '
                     f'width="{max(mb - ma, 2):.1f}" height="10" rx="2"/>')
        s.append(f'<text class="bar-label" x="{min(xb + 6, fr.R + 4):.1f}" y="{y + 4:.1f}">'
                 f'{escape(row["mag"])}</text></g>')
    s.append("</svg>")
    return "\n".join(s)


# --- long-term outlook ---------------------------------------------------------

def _nice_ticks(lo, hi, count=3):
    """Round tick values inside [lo, hi]: the widest 1/2/2.5/5 step giving >= `count` ticks."""
    span = hi - lo
    if not np.isfinite(span) or span <= 0:
        return [lo]
    e = math.floor(math.log10(span))
    for step in [m * 10.0 ** k for k in range(e, e - 3, -1) for m in (5, 2.5, 2, 1)]:
        first = math.ceil(lo / step - 1e-9) * step
        ticks = [round(first + k * step, 10) for k in range(int((hi - first) / step + 1e-9) + 1)]
        if len(ticks) >= count:
            return ticks
    return [lo, hi]


def _range(values, zero=False, pad=0.06):
    """(lo, hi) of the finite values, padded; from 0 if `zero`."""
    v = np.concatenate([np.asarray(x, float).ravel() for x in values])
    v = v[np.isfinite(v)]
    if v.size == 0:
        return None
    lo, hi = (0.0 if zero else float(v.min())), float(v.max())
    if hi - lo < 1e-6:
        lo, hi = lo - 0.5, hi + 0.5
    span = hi - lo
    return (lo if zero else lo - pad * span), hi + pad * span


def _fmt_tick(v):
    return f"{v:g}"


# The magnitude axis covers at most this many magnitudes below the brightest value:
# near conjunction or at very high phase angle Horizons gives V 30+, which would
# squeeze the useful range into a thin band.
MAG_SPAN = 6.0


def longterm_chart(data, site_labels, today_index, chart_id, airmass_max, moon_min_sep,
                   trails=None, binning=(1,)):
    """Stacked panels sharing one date axis (one value per night).

    data: longterm.outlook(); site_labels: {site: short label}; trails: {site:
    allowed trail in arcsec, unbinned} and binning: for the max exposures in the
    hover values. Panels:
    observable hours per site (+ a strip for nights with the Moon close),
    magnitude (bright up), rate of motion, phase angle, distances r and delta.
    """
    dates = data["dates"]
    n = len(dates)
    W, L, R = 720, 64, 684
    dx = (R - L) / n

    def x(i):
        return L + (i + 0.5) * dx

    sites = list(data["hours"])
    site_cls = {s: f"lt-site{k + 1}" for k, s in enumerate(sites)}
    mag_label = "V" if data["mag_name"] == "V" else "Total (T)"
    panels = [
        {"title": f"Observable hours per night (airmass < {airmass_max}, Sun below −12°)",
         "series": [(site_labels.get(s, s), data["hours"][s], site_cls[s]) for s in sites],
         "zero": True, "unit": " h", "h": 96, "strip": True, "labels": True},
        {"title": f"{mag_label} magnitude (brighter up)", "series": [("mag", data["mag"], "lt-ink")],
         "invert": True, "h": 72, "span": MAG_SPAN},
        {"title": "Rate (″/min, geocentric)", "series": [("rate", data["rate"], "lt-ink")],
         "zero": True, "h": 72},
        {"title": "Phase angle (°)", "series": [("alpha", data["alpha"], "lt-ink")], "h": 72},
        {"title": "Distance (au) from the Sun (r) and the Earth (Δ)",
         "series": [("r", data["r"], "lt-ink"), ("Δ", data["delta"], "lt-ink lt-dash")],
         "zero": True, "h": 72, "labels": True},
    ]

    s, y, frames = [], 26, []
    for p in panels:
        top = y + 16
        bottom = top + p["h"]
        frames.append((p, y, top, bottom))
        y = bottom + (30 if p.get("strip") else 14)
    axis_y = y - 6
    H = axis_y + 40

    s.append(f'<svg class="chart lt" id="{chart_id}" viewBox="0 0 {W} {H}" role="img" '
             f'aria-label="Long-term outlook: observable hours, magnitude, phase angle and distances">')

    # month gridlines; month names below, the year on a second row (first month, January)
    first_top, last_bottom = frames[0][2], frames[-1][3]
    starts = [i for i, d in enumerate(dates) if d.day == 1]
    for k, i in enumerate(starts):
        xm = L + i * dx
        s.append(f'<line class="grid" x1="{xm:.1f}" x2="{xm:.1f}" y1="{first_top}" y2="{last_bottom}"/>')
        if xm < R - 20:
            s.append(f'<text class="axis-label" x="{xm + 3:.1f}" y="{axis_y + 14}">{dates[i]:%b}</text>')
            if k == 0 or dates[i].month == 1:
                s.append(f'<text class="axis-label" x="{xm + 3:.1f}" y="{axis_y + 30}">{dates[i]:%Y}</text>')
    if 0 <= today_index < n:
        xt = x(today_index)
        s.append(f'<line class="today" x1="{xt:.1f}" x2="{xt:.1f}" y1="{first_top}" y2="{last_bottom}"/>')
        s.append(f'<text class="today-label" x="{xt + 4:.1f}" y="{first_top + 11}">tonight</text>')

    for k_panel, (p, ytitle, top, bottom) in enumerate(frames):
        title, values = p["title"], [np.asarray(v, float) for _, v, _ in p["series"]]
        rng = _range(values, zero=p.get("zero", False))
        both = np.concatenate(values)
        if p.get("span") and np.isfinite(both).any() and np.nanmax(both) - np.nanmin(both) > p["span"]:
            # axis limited to `span` below the brightest; the lines run off the edge (clipped)
            limit = float(np.nanmin(both)) + p["span"]
            title += f"; fainter than {limit:.1f} off the chart"
            rng = (_range([np.where(v <= limit, v, np.nan) for v in values])[0], limit)
        s.append(f'<text class="panel-title" x="{L}" y="{ytitle + 8}">{escape(title)}</text>')
        clip = f"{chart_id}-p{k_panel}"
        s.append(f'<clipPath id="{clip}"><rect x="{L}" y="{top - 2}" width="{R - L}" '
                 f'height="{bottom - top + 4}"/></clipPath>')
        s.append(f'<line class="baseline" x1="{L}" x2="{R}" y1="{bottom}" y2="{bottom}"/>')
        if rng is None:
            s.append(f'<text class="axis-label" x="{(L + R) / 2}" y="{(top + bottom) / 2}" '
                     f'text-anchor="middle">no data</text>')
            continue
        lo, hi = rng
        if p.get("unit") == " h":
            hi = max(4.0, math.ceil(hi / 2) * 2)

        def yv(v, lo=lo, hi=hi, top=top, bottom=bottom, inv=p.get("invert", False)):
            f = (v - lo) / (hi - lo)
            return top + f * (bottom - top) if inv else bottom - f * (bottom - top)

        ticks = _nice_ticks(lo, hi, 2 if p["h"] < 90 else 3)
        ticks = [t for t in ticks if top - 1 <= yv(t) <= bottom + 1]
        for k, tv in enumerate(ticks):
            yt = yv(tv)
            if abs(yt - bottom) > 1:
                s.append(f'<line class="grid" x1="{L}" x2="{R}" y1="{yt:.1f}" y2="{yt:.1f}"/>')
            unit = p.get("unit", "") if k == len(ticks) - 1 else ""
            s.append(f'<text class="axis-label" x="{L - 6}" y="{yt + 4:.1f}" text-anchor="end">'
                     f'{_fmt_tick(tv)}{unit}</text>')

        ends = []
        for label, vals, cls in p["series"]:
            vals = np.asarray(vals, float)
            for i, j in true_runs(np.isfinite(vals)):
                pts = " ".join(f"{x(k):.1f},{yv(vals[k]):.1f}" for k in range(i, j))
                if j - i == 1:
                    pts += f" {x(i) + 0.5:.1f},{yv(vals[i]):.1f}"
                s.append(f'<polyline class="lt-line {cls}" clip-path="url(#{clip})" points="{pts}"/>')
            if p.get("labels") and np.isfinite(vals).any():
                k = int(np.flatnonzero(np.isfinite(vals))[-1])
                ends.append([yv(vals[k]), label])
        ends.sort()
        for k in range(1, len(ends)):  # keep direct labels apart
            ends[k][0] = max(ends[k][0], ends[k - 1][0] + 12)
        for ye, label in ends:
            s.append(f'<text class="series-label" x="{R + 4}" y="{ye + 4:.1f}">{escape(label)}</text>')

        if p.get("strip"):
            ys = bottom + 8
            s.append(f'<text class="axis-label" x="{L - 6}" y="{ys + 8}" text-anchor="end">Moon</text>')
            for i, j in true_runs(data["moon_close"]):
                s.append(f'<rect class="lt-moon" x="{L + i * dx:.1f}" y="{ys}" '
                         f'width="{max((j - i) * dx, 1.5):.1f}" height="10" rx="1"/>')

    s.append(f'<line class="cross" x1="0" x2="0" y1="{first_top}" y2="{last_bottom}" style="display:none"/>')
    s.append(f'<rect class="hit" x="{L}" y="{first_top}" width="{R - L}" height="{last_bottom - first_top}"/>')
    s.append("</svg>")

    def rnd(v, nd):
        return [None if not np.isfinite(a) else round(float(a), nd) for a in np.asarray(v, float)]

    hover = {"w": W, "x0": L, "dx": round(dx, 4), "start": dates[0].isoformat(),
             "sites": [[site_labels.get(st, st), rnd(data["hours"][st], 1)] for st in sites],
             "mag": [data["mag_name"], rnd(data["mag"], 1)], "rate": rnd(data["rate"], 2),
             "alpha": rnd(data["alpha"], 1),
             "r": rnd(data["r"], 3), "delta": rnd(data["delta"], 3),
             "moon": rnd(data["moon_elong"], 0), "illum": rnd(data["moon_illum"], 0),
             "close": [int(c) for c in data["moon_close"]], "sep": moon_min_sep,
             "trails": [[site_labels.get(st, st), a] for st, a in (trails or {}).items()],
             "bins": list(binning)}
    svg = "\n".join(s)
    return svg.replace('<svg class="chart lt"',
                       f"<svg data-series='{escape(json.dumps(hover), quote=True)}' class=\"chart lt\"", 1)
