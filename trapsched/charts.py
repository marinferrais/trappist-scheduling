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


def altitude_chart(name, eph, moon, win, airmass_max, chart_id):
    """Altitude of the target and the Moon over the night at one site."""
    sl = night_slice(moon)
    times = parse_times(moon)[sl]
    flags = sky_flags(moon)[sl]
    moon_alt = as_float(moon["EL"])[sl]
    alt = as_float(eph["EL"])[sl]
    airmass = as_float(eph["airmass"])[sl]
    illum = float(np.nanmedian(as_float(eph["lunar_illum"])))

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
            "moon": [r(v) for v in moon_alt]}
    svg = "\n".join(s)
    return svg.replace('<svg class="chart alt"',
                       f"<svg data-series='{escape(json.dumps(data), quote=True)}' class=\"chart alt\"", 1)


def overview_chart(rows, moon, chart_id):
    """Observable window of each target at one site.

    rows: list of dicts with name, href, win (t1, t2), mag (str), tip (str).
    """
    sl = night_slice(moon)
    times = parse_times(moon)[sl]
    flags = sky_flags(moon)[sl]
    rows = sorted(rows, key=lambda r: r["win"][0])
    row_h, top, bottom = 24, 30, 10
    height = top + row_h * len(rows) + bottom
    fr = Frame(times[0] - STEP / 2, times[-1] + STEP / 2, 720, height, 150, 60, top, bottom)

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
        s.append(f'<text class="bar-label" x="{min(xb + 6, fr.R + 4):.1f}" y="{y + 4:.1f}">'
                 f'{escape(row["mag"])}</text></g>')
    s.append("</svg>")
    return "\n".join(s)
