"""Finder charts: sky image (CDS hips2fits) + SVG overlay.

For each target observable from a site tonight:
- background image on a gnomonic (TAN) grid, north up, east left
  (Pan-STARRS r north of Dec -29°, DSS2 red elsewhere),
- the target track over the observable window with hourly ticks,
- the camera field of view at the start and end of the window,
- other known small bodies in the field (SkyBoT) and their motion during the window,
- Gaia DR3 bright stars passing close to the track (contamination warning).

The image is the only raster; everything drawn on it is SVG so it follows
the page's light/dark colours (the image itself is inverted in light mode).
"""

import math
import traceback
from concurrent.futures import ThreadPoolExecutor
from html import escape

import astropy.units as u
import numpy as np
from astropy.coordinates import SkyCoord
from astropy.time import Time
from astropy.wcs import WCS
from astroquery.hips2fits.core import hips2fitsClass
from astroquery.imcce import SkybotClass
from astroquery.vizier import Vizier
from PIL import Image

from .charts import parse_times
from .ephem import as_float


# --- geometry ---------------------------------------------------------------

def make_wcs(center, field_deg, npix):
    w = WCS(naxis=2)
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    w.wcs.crval = [center.ra.deg, center.dec.deg]
    w.wcs.crpix = [npix / 2 + 0.5, npix / 2 + 0.5]
    w.wcs.cdelt = [-field_deg / npix, field_deg / npix]   # east left, north up
    w.pixel_shape = (npix, npix)
    return w


def to_svg(w, coords, npix):
    """Sky -> SVG pixel coordinates (image row 0 is north)."""
    x, y = w.world_to_pixel(coords)
    return np.asarray(x) + 0.5, npix - np.asarray(y) - 0.5


def window_track(eph, win):
    times = parse_times(eph)
    idx = [i for i, t in enumerate(times) if win[0] <= t <= win[1]]
    ra, dec = as_float(eph["RA"])[idx], as_float(eph["DEC"])[idx]
    return [times[i] for i in idx], SkyCoord(ra, dec, unit="deg")


def field_geometry(track, fov_arcmin, max_field_arcmin):
    """Chart centre (middle of the track's bounding box) and field width (deg)."""
    w0 = make_wcs(track[len(track) // 2], 1.0, 3600)          # 1"/pixel scratch grid
    x, y = w0.world_to_pixel(track)
    center = w0.pixel_to_world((x.min() + x.max()) / 2, (y.min() + y.max()) / 2)
    extent = max(x.max() - x.min(), y.max() - y.min()) / 60   # arcmin
    field = max(extent * 1.15 + fov_arcmin * 1.1, fov_arcmin * 1.6)
    return center, min(field, max_field_arcmin) / 60


def closest_approach(px, py, sx, sy):
    """Min distance (pixels) from point (px, py) to the polyline (sx, sy) + segment index/fraction."""
    best = (np.inf, 0, 0.0)
    for i in range(max(len(sx) - 1, 1)):
        ax, ay = sx[i], sy[i]
        bx, by = (sx[i + 1], sy[i + 1]) if len(sx) > 1 else (ax, ay)
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        f = 0.0 if L2 == 0 else min(max(((px - ax) * dx + (py - ay) * dy) / L2, 0.0), 1.0)
        d = math.hypot(px - (ax + f * dx), py - (ay + f * dy))
        if d < best[0]:
            best = (d, i, f)
    return best


def nice_length(arcmin):
    for v in [1, 2, 5, 10, 15, 20, 30, 60]:
        if v >= arcmin:
            return v
    return 60


# --- services -----------------------------------------------------------------

def _retry(fn, tries=2, wait=5):
    """Call fn(); on failure wait and retry (public services are sometimes slow)."""
    import time
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:
            if attempt == tries - 1 or "No table found" in str(e):
                raise
            time.sleep(wait)


def sky_image(w, center, cfg_f, path):
    hips = cfg_f["hips_north"] if center.dec.deg > cfg_f["panstarrs_min_dec"] else cfg_f["hips_south"]
    arr = _retry(lambda: hips2fitsClass().query_with_wcs(
        hips=hips, wcs=w, format="jpg", min_cut=0.5, max_cut=99.7, stretch="asinh", cmap="Greys_r"))
    img = Image.fromarray(np.asarray(arr)[..., 0] if np.ndim(arr) == 3 else np.asarray(arr))
    img.save(path, quality=82, optimize=True)
    return "Pan-STARRS DR1 r" if "PanSTARRS" in hips else "DSS2 red"


def other_ssos(center, radius_deg, epoch, location, exclude, target_pos, max_mag, max_count):
    try:
        res = _retry(lambda: SkybotClass().cone_search(center, radius_deg * u.deg, Time(epoch),
                                                       location=location))
    except Exception as e:                       # SkyBoT reports an empty field as an error
        if "No table found" in str(e) or "No solar system object" in str(e):
            return []
        raise
    rows = []
    for r in res:
        v = float(np.ma.filled(np.ma.asarray(r["V"], dtype=float), np.nan))
        name = str(r["Name"])
        num = r["Number"] if "Number" in res.colnames else None
        num = "" if num is None or np.ma.is_masked(num) else str(num)
        ra = float(u.Quantity(r["RA"], u.deg).value)
        dec = float(u.Quantity(r["DEC"], u.deg).value)
        if name.lower() in exclude or num in exclude or not (v <= max_mag):
            continue
        # the target itself (comet names may differ between Horizons and SkyBoT)
        if SkyCoord(ra, dec, unit="deg").separation(target_pos) < 30 * u.arcsec:
            continue
        rows.append({"name": f"({num}) {name}" if num and num != "--" else name,
                     "ra": ra, "dec": dec, "v": v,
                     "dra": float(u.Quantity(r["RA_rate"], u.arcsec / u.h).value),
                     "ddec": float(u.Quantity(r["DEC_rate"], u.arcsec / u.h).value)})
    return sorted(rows, key=lambda r: r["v"])[:max_count]


VIZIER_SERVERS = ["vizier.cds.unistra.fr", "vizier.cfa.harvard.edu", "vizier.nao.ac.jp"]


def bright_stars(center, radius_deg, gmax):
    res, errors = None, []
    for server in VIZIER_SERVERS:                 # any single VizieR server may be down
        v = Vizier(columns=["RA_ICRS", "DE_ICRS", "Gmag"], column_filters={"Gmag": f"<{gmax}"},
                   row_limit=-1)
        v.VIZIER_SERVER, v.TIMEOUT = server, 30
        try:
            res = v.query_region(center, radius=radius_deg * u.deg, catalog="I/355/gaiadr3")
            break
        except Exception as e:
            errors.append(f"{server}: {str(e).splitlines()[0][:60]}")
    else:
        raise RuntimeError("; ".join(errors))
    if not res:
        return []
    t = res[0]
    return [(float(a), float(d), float(g)) for a, d, g in zip(t["RA_ICRS"], t["DE_ICRS"], t["Gmag"])]


# --- one chart ------------------------------------------------------------------

def finder_chart(task, cfg, out_dir):
    """Build the image + SVG overlay for one target and site. Returns an HTML fragment."""
    cf = cfg["finder"]
    npix = cf["npix"]
    site, name, win = task["site"], task["name"], task["win"]
    fov = cf["fov_arcmin"][site]
    times, track = window_track(task["eph"], win)
    if len(times) == 0:
        return "<p>No track in the observable window.</p>"

    center, field = field_geometry(track, fov, cf["max_field_arcmin"])
    w = make_wcs(center, field, npix)
    scale = field * 3600 / npix                                   # arcsec / pixel
    radius = field / 2 * math.sqrt(2)
    img_name = f"{task['slug']}-{site}.jpg"
    survey = sky_image(w, center, cf, out_dir / img_name)

    sx, sy = to_svg(w, track, npix)
    clipped = bool(((sx < 0) | (sx > npix) | (sy < 0) | (sy > npix)).any())
    t_mid = times[len(times) // 2]
    hours = (win[1] - win[0]).total_seconds() / 3600

    s = [f'<svg class="finder-overlay" viewBox="0 0 {npix} {npix}" aria-hidden="true">']

    # field of view at the start and end of the window
    half = fov * 60 / scale / 2
    for k, cls in [(0, "fov"), (-1, "fov fov-end")]:
        if k == -1 and math.hypot(sx[-1] - sx[0], sy[-1] - sy[0]) < 8:
            break
        x, y = sx[k], sy[k]
        s.append(f'<rect class="{cls}" x="{x - half:.1f}" y="{y - half:.1f}" '
                 f'width="{2 * half:.1f}" height="{2 * half:.1f}"/>')
        s.append(f'<text class="fl" x="{x - half + 4:.1f}" y="{y - half + 16:.1f}">'
                 f'FOV {times[k]:%H:%M}</text>')

    # other small bodies: position at mid-window + motion over the window
    note_sso = ""
    try:
        exclude = {str(x).lower() for x in task["ids"]}
        ssos = other_ssos(center, radius, t_mid.isoformat(), cfg["sites"][site]["code"], exclude,
                          track[len(track) // 2], cf["sso_max_mag"], cf["sso_max_count"])
        for o in ssos:
            c = SkyCoord(o["ra"], o["dec"], unit="deg")
            dt0 = (win[0] - t_mid).total_seconds() / 3600
            dt1 = (win[1] - t_mid).total_seconds() / 3600
            a = c.spherical_offsets_by(o["dra"] * dt0 * u.arcsec, o["ddec"] * dt0 * u.arcsec)
            b = c.spherical_offsets_by(o["dra"] * dt1 * u.arcsec, o["ddec"] * dt1 * u.arcsec)
            (x0, x1, xm), (y0, y1, ym) = to_svg(w, SkyCoord([a, b, c]), npix)
            if not (0 <= xm <= npix and 0 <= ym <= npix):
                continue
            tip = (f"{o['name']} · V {o['v']:.1f} · "
                   f"{math.hypot(o['dra'], o['ddec']) / 60:.2f}″/min")
            s.append(f'<g class="sso"><title>{escape(tip)}</title>'
                     f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}"/>'
                     f'<circle cx="{xm:.1f}" cy="{ym:.1f}" r="6"/>'
                     f'<text class="fl" x="{xm + 9:.1f}" y="{ym + 5:.1f}">{o["v"]:.1f}</text></g>')
        note_sso = (f"{len(ssos)} other known object(s) with V ≤ {cf['sso_max_mag']} (orange, "
                    f"V magnitude; line = motion {win[0]:%H:%M}–{win[1]:%H:%M}, hover for names)"
                    if ssos else f"No other known object with V ≤ {cf['sso_max_mag']} in the field")
    except Exception as e:
        note_sso = f"SkyBoT unavailable ({escape(str(e).splitlines()[0][:80])})"

    # hourly ticks: which ones get a label (>= 45 px from the previous label)
    ticks, last = [], None
    for k, t in enumerate(times):
        if not (t.minute == 0 or k in (0, len(times) - 1)):
            continue
        label = ""
        if last is None or math.hypot(sx[k] - sx[last], sy[k] - sy[last]) >= 45:
            label = f"{t:%H:%M}" if k in (0, len(times) - 1) else f"{t:%H}h"
            last = k
        ticks.append((k, t, label))
    # label boxes already used (x0, y0, x1, y1): tick labels sit right of their point
    taken = [(sx[k] + 6, sy[k] - 22, sx[k] + 8 + 9 * len(lab), sy[k] - 4) for k, _, lab in ticks if lab]

    # bright stars close to the track, numbered in time order
    warnings = []
    try:
        for ra, dec, g in bright_stars(center, radius, cf["bright_star_gmag"]):
            px, py = to_svg(w, SkyCoord(ra, dec, unit="deg"), npix)
            d, i, f = closest_approach(float(px), float(py), sx, sy)
            if d * scale <= cf["bright_star_warn_arcsec"]:
                t = times[i] + (times[min(i + 1, len(times) - 1)] - times[i]) * f
                warnings.append((t, d * scale, g, float(px), float(py)))
        warnings.sort()
    except Exception as e:
        warnings = None
        print(f"Gaia query failed for {name} {site}: {e}")

    rings = [(px, py) for _, _, _, px, py in warnings or []]
    labels = []
    for n, (t, d, g, px, py) in enumerate(warnings or [], 1):
        w_lab = 12 + 9 * len(str(n))
        # candidate positions around the ring: (x, y, anchor) -> box
        cands = [(px - 17, py - 10, "end"), (px - 17, py + 20, "end"), (px + 17, py + 22, "start"),
                 (px, py - 20, "middle"), (px, py + 32, "middle"), (px + 17, py - 12, "start")]

        def box(x, y, anchor):
            x0 = x - w_lab if anchor == "end" else x - w_lab / 2 if anchor == "middle" else x
            return (x0, y - 14, x0 + w_lab, y + 3)

        def free(b):
            hits_box = any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in taken)
            hits_ring = any(b[0] - 14 < rx < b[2] + 14 and b[1] - 14 < ry < b[3] + 14 for rx, ry in rings)
            return not (hits_box or hits_ring)

        x, y, anchor = next((c for c in cands if free(box(*c))), cands[0])
        taken.append(box(x, y, anchor))
        labels.append(f'<text class="fl" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}">⚠{n}</text>')
        s.append(f'<g class="warn"><title>⚠{n}: G {g:.1f} star, {d:.0f}″ from the track '
                 f'at {t:%H:%M} UT</title>'
                 f'<circle class="ring-under" cx="{px:.1f}" cy="{py:.1f}" r="14"/>'
                 f'<circle class="ring" cx="{px:.1f}" cy="{py:.1f}" r="14"/></g>')

    # target track + hourly ticks, then all labels on top
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(sx, sy))
    s.append(f'<polyline class="track" points="{pts}"/>')
    for k, t, label in ticks:
        s.append(f'<g class="tick-pt"><title>{escape(name)} at {t:%H:%M} UT</title>'
                 f'<circle cx="{sx[k]:.1f}" cy="{sy[k]:.1f}" r="4"/>'
                 + (f'<text class="tl" x="{sx[k] + 8:.1f}" y="{sy[k] - 8:.1f}">{label}</text>' if label else "")
                 + "</g>")
    s.append('<g class="warn">' + "".join(labels) + "</g>")

    # compass (N up, E left) and scale bar
    cx, cy = npix - 40, 70
    s.append(f'<g class="compass"><line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - 40}"/>'
             f'<line x1="{cx}" y1="{cy}" x2="{cx - 40}" y2="{cy}"/>'
             f'<text class="fl" x="{cx}" y="{cy - 46}" text-anchor="middle">N</text>'
             f'<text class="fl" x="{cx - 48}" y="{cy + 5}" text-anchor="end">E</text></g>')
    bar_arcmin = nice_length(field * 60 / 5)
    bar = bar_arcmin * 60 / scale
    s.append(f'<g class="scalebar"><line x1="24" y1="{npix - 28}" x2="{24 + bar:.1f}" y2="{npix - 28}"/>'
             f'<text class="fl" x="{24 + bar / 2:.1f}" y="{npix - 36}" text-anchor="middle">'
             f"{bar_arcmin}′</text></g>")
    s.append("</svg>")

    if warnings is None:
        warn_html = "<li>Gaia bright-star check unavailable.</li>"
    elif warnings:
        warn_html = "".join(
            f'<li class="warn-item"><span aria-hidden="true">⚠</span>{n} G {g:.1f} star {d:.0f}″ '
            f"from the track at {t:%H:%M} UT</li>" for n, (t, d, g, _, _) in enumerate(warnings, 1))
    else:
        warn_html = (f"<li>No Gaia star brighter than G {cf['bright_star_gmag']} within "
                     f"{cf['bright_star_warn_arcsec']}″ of the track.</li>")
    clip_note = " The track is longer than the chart and is cut at the edges." if clipped else ""
    return f"""<div class="finder"><div class="finder-inner">
<img src="../finder/{img_name}" width="{npix}" height="{npix}" loading="lazy"
 alt="{escape(survey)} image of the field of {escape(name)} with its track from {win[0]:%H:%M} to {win[1]:%H:%M} UT">
{''.join(s)}
</div></div>
<p class="sub">Field {field * 60:.0f}′ × {field * 60:.0f}′ ({survey}), north up, east left. Track {win[0]:%H:%M}–{win[1]:%H:%M} UT ({hours:.1f} h) with hourly ticks; squares: {fov}′ field of view at the start and end.{clip_note}</p>
<ul class="finder-notes"><li>{note_sso}</li>{warn_html}</ul>"""


def build_all(tasks, cfg, out_dir):
    """Run finder_chart for all tasks in parallel. Returns {(slug, site): html}."""
    out_dir.mkdir(parents=True, exist_ok=True)

    def one(task):
        try:
            return finder_chart(task, cfg, out_dir)
        except Exception as e:
            print(f"Finder chart failed for {task['name']} {task['site']}: {e}")
            traceback.print_exc()
            return f"<p>Finder chart unavailable ({escape(str(e).splitlines()[0][:100])}).</p>"

    with ThreadPoolExecutor(max_workers=cfg["finder"]["workers"]) as pool:
        results = list(pool.map(one, tasks))
    return {(t["slug"], t["site"]): html for t, html in zip(tasks, results)}
