"""Static website: tonight's overview + one page per target."""

import re
from datetime import timedelta
from html import escape
from pathlib import Path

import numpy as np
import pandas as pd
from astropy.time import Time

from . import charts, ephem, finder, longterm, targets, visibility
from .ephem import as_float

TABLE_COLUMNS = {
    "asteroids": ["Name", "Number", "Type", "Project", "Priority", "Status", "Period",
                  "Visi TN", "Visi TS", "APmag", "Phase Angle", "Moon", "Rate", "Note"],
    "comets": ["Name", "Type", "Project", "Priority", "Status", "Visi TN", "Visi TS",
               "Tmag", "Nmag", "Phase Angle", "r", "delta", "Moon", "Rate", "Note"],
}
FACTS = {
    "asteroids": ["Type", "Project", "Priority", "Status", "Period", "APmag", "Phase Angle",
                  "Moon", "Rate", "Note"],
    "comets": ["Type", "Project", "Priority", "Status", "Tmag", "Nmag", "Phase Angle", "r",
               "delta", "Moon", "Rate", "Note"],
}
UNITS = {"Phase Angle": "°", "Rate": " ″/min", "r": " au", "delta": " au", "Period": " h"}
TITLES = {"asteroids": "Asteroids", "comets": "Comets"}


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-") or "target"


def _text(v):
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v)) if abs(v) > 1000 else f"{v:g}"
    return str(v)


def _visi_sort_key(text):
    """Visi 'HH:MM - HH:MM' -> hours after 12:00 UT, for sorting by night order."""
    m = re.match(r"(\d\d):(\d\d)", text or "")
    if not m:
        return ""
    return f"{(int(m[1]) - 12) % 24 + int(m[2]) / 60:.2f}"


def _moon_values(text):
    """(elongation deg, illumination %) from a sheet 'Moon' value like ' 18° / 85%'."""
    m = re.match(r"\s*(\d+)°?(?:\s*/\s*(\d+))?", text or "")
    if not m:
        return None, None
    return int(m[1]), (int(m[2]) if m[2] else None)


def _moon_rule(vis):
    """'Moon up, ≥ 25% lit and within 30°' (legend text)."""
    lit = f", ≥ {vis['moon_min_illum']:g}% lit" if vis.get("moon_min_illum") else ""
    return f"Moon up{lit} and within {vis['moon_min_sep']:g}°"


def _moon_close(eph, moon, vis, win):
    """Moon-close samples within tonight's window `win` at one site.

    Returns (mask, [(t1, t2)], closest distance deg, illumination %); no
    samples when there is no window (too short to be reported).
    """
    mask = visibility.moon_close_mask(eph, moon, vis["airmass_max"], vis["moon_min_sep"],
                                      vis.get("moon_min_illum", 0))
    times = charts.parse_times(eph)
    if win is not None:
        mask &= np.array([win[0] <= t <= win[1] for t in times])
    if win is None or not mask.any():
        return np.zeros(len(times), bool), [], None, None
    return (mask, visibility.runs(times, mask),
            float(np.nanmin(as_float(eph["lunar_elong"])[mask])),
            float(np.nanmedian(as_float(eph["lunar_illum"])[mask])))


def _moon_cell(text, vis, tag="td", attrs=""):
    """Moon value, flagged when the Moon is close and bright enough (vis: config)."""
    elong, illum = _moon_values(text)
    if (elong is None or elong >= vis["moon_min_sep"]
            or (illum is not None and illum < vis.get("moon_min_illum", 0))):
        return f"<{tag}{attrs}>{escape(text)}</{tag}>"
    return (f'<{tag}{attrs} class="moon-warn" title="{escape(_moon_rule(vis))} (at 23:59 UT)">'
            f'<span class="warn-icon" aria-hidden="true">☾</span> {escape(text.strip())}</{tag}>')


def _fmt_exposure(seconds):
    """'90 s', '12 min' or '' (no rate)."""
    if seconds is None or not np.isfinite(seconds):
        return ""
    return f"{seconds:.0f} s" if seconds < 600 else f"{seconds / 60:.0f} min"


def _trail_arcsec(cfg, site):
    """Allowed trail (arcsec) at a site, unbinned: max_trail_px * pixel scale."""
    e = cfg["exposure"]
    return e["max_trail_px"] * e["pixel_scale"][site]


def _exposures(rate, cfg, site, strong=False):
    """'89 s · 2×2: 178 s': max exposure at `rate` ("/min) for each binning, or ''."""
    out = []
    for b in cfg["exposure"]["binning"]:
        t = float(visibility.max_exposure(rate, b * cfg["exposure"]["pixel_scale"][site],
                                          cfg["exposure"]["max_trail_px"]))
        text = _fmt_exposure(t)
        if not text:
            return ""
        text = f"<strong>{text}</strong>" if strong and b == 1 else text
        out.append(text if b == 1 else f"{b}×{b}: {text}")
    return " · ".join(out)


def _exposure_rule(cfg, site):
    e = cfg["exposure"]
    return f"trail ≤ {e['max_trail_px']:g} px at {e['pixel_scale'][site]:g}″/px unbinned"


def _window_rates(eph, win):
    """(slowest, fastest) rate ("/min) during tonight's window, or None."""
    if win is None:
        return None
    inside = np.array([win[0] <= t <= win[1] for t in charts.parse_times(eph)])
    r = visibility.rates(eph)[inside]
    r = r[np.isfinite(r)]
    return (float(r.min()), float(r.max())) if r.size else None


def _page(title, body, root, generated):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{escape(title)}</title>
<link rel="stylesheet" href="{root}site.css">
</head>
<body>
<main>
{body}
<footer>Updated {generated:%Y-%m-%d %H:%M} UTC from JPL Horizons and SsODNet. Times in UT.</footer>
</main>
<script src="{root}site.js"></script>
</body>
</html>
"""


def _links(kind, row, cfg):
    name = _text(row.get("Name"))
    number = _text(row.get("Number")) if kind == "asteroids" else ""
    q = number or name
    out = []
    for label, tpl in cfg["site"]["links"][kind].items():
        url = tpl.format(q=q, name=name.replace(" ", "_") if "ssocard" in tpl else name)
        out.append(f'<a href="{escape(url)}" rel="noopener">{escape(label)}</a>')
    return " · ".join(out)


def _target_page(kind, row, ephs, moons, cfg, slug, generated, night, finders, outlook=None):
    name = _text(row["Name"])
    number = _text(row.get("Number")) if kind == "asteroids" else ""
    heading = f"({number}) {name}" if number else name
    vis = cfg["visibility"]
    min_h = vis["min_hours"][kind]

    facts = []
    for c in FACTS[kind]:
        if c not in row.index or not _text(row.get(c)):
            continue
        facts.append(f"<div><dt>{escape(c)}</dt>"
                     + (_moon_cell(_text(row.get(c)), vis, "dd") if c == "Moon" else
                        f"<dd>{escape(_text(row.get(c)))}{UNITS.get(c, '')}</dd>")
                     + "</div>")
        ref = (ephs or {}).get(cfg["reference_site"])
        if c == "Rate" and ref is not None:  # same epoch as Rate, unrounded rate
            i = ephem.row_nearest(ref, Time(f"{night.isoformat()}T23:59").jd)
            text = _exposures(visibility.rates(ref)[i], cfg, cfg["reference_site"])
            if text:
                facts.append(f'<div title="{escape(_exposure_rule(cfg, cfg["reference_site"]))}'
                             f', at the rate above">'
                             f"<dt>Max exposure</dt><dd>{text}</dd></div>")
    facts = "".join(facts)

    sections = []
    for site, s in cfg["sites"].items():
        label = cfg["site"]["labels"].get(site, site)
        visi = _text(row.get(f"Visi {site}")) or "-"
        if ephs is None or site not in ephs:
            sections.append(f"<section><h2>{escape(label)}</h2><p>No ephemeris (query failed).</p></section>")
            continue
        win = visibility.window(ephs[site], vis["airmass_max"], min_h)
        mask, close, closest, illum = _moon_close(ephs[site], moons[site], vis, win)
        svg = charts.altitude_chart(name, ephs[site], moons[site], win, vis["airmass_max"],
                                    f"alt-{slug}-{site}", moon_close=mask)
        status = f"Observable {visi} UT" if visi != "-" else "Not observable tonight"
        motion = ""
        wr = _window_rates(ephs[site], win)
        if wr is not None:
            span = f"{wr[0]:.2f}–{wr[1]:.2f}" if wr[1] - wr[0] >= 0.005 else f"{wr[1]:.2f}"
            motion = (f'<p class="sub">Rate {span}″/min during the window: max exposure '
                      f'{_exposures(wr[1], cfg, site, strong=True)} '
                      f'({escape(_exposure_rule(cfg, site))})</p>')
        warn, key = "", ""
        if close:
            spans = ", ".join(f"{a:%H:%M}–{b:%H:%M}" for a, b in close)
            warn = (f'<p class="moon-note"><span class="warn-icon" aria-hidden="true">☾</span> '
                    f'Moon above the horizon and within {vis["moon_min_sep"]}° of the target '
                    f'{spans} UT (closest {closest:.0f}°, {illum:.0f}% illuminated)</p>')
            key = f'<li><span class="key key-moonwarn"></span>Moon within {vis["moon_min_sep"]}°</li>'
        sections.append(f"""<section>
<h2>{escape(label)}</h2>
<p class="sub">{escape(status)} (airmass &lt; {vis['airmass_max']}, astronomical twilight or darker)</p>
{motion}
{warn}
<ul class="legend"><li><span class="key key-target"></span>{escape(name)}</li><li><span class="key key-moon"></span>Moon</li><li><span class="key key-win"></span>observable</li>{key}</ul>
<div class="chart-wrap"><div class="chart-inner">{svg}<div class="tip" hidden></div></div></div>
{('<h3>Finder chart</h3>' + finders[site]) if site in finders else ''}
</section>""")

    extra = ""
    if kind == "asteroids" and _text(row.get("Period Test")):
        periods = [p.strip() for p in _text(row["Period Test"]).split("--") if p.strip()]
        extra = ("<section><h2>Spin periods in SsODNet</h2><ul class=\"periods\">"
                 + "".join(f"<li>{escape(p)}</li>" for p in periods) + "</ul></section>")

    body = f"""<p class="back"><a href="../index.html">← All targets</a></p>
<h1>{escape(heading)}</h1>
<p class="sub">Night of {night:%d %b} → {night + timedelta(1):%d %b %Y} · {_links(kind, row, cfg)}</p>
<dl class="facts">{facts}</dl>
{''.join(sections)}
{_outlook_section(outlook, cfg, slug)}
{extra}"""
    return _page(f"{name} · TRAPPIST", body, "../", generated)


def _outlook_section(outlook, cfg, slug):
    """Long-term chart section; a short note if the ephemeris failed; '' if not built."""
    if outlook is None:
        return ""
    if isinstance(outlook, str):
        return (f"<section><h2>Outlook</h2><p>Long-term ephemeris unavailable "
                f"({escape(outlook)}).</p></section>")
    vis, days_before = cfg["visibility"], cfg["long_term"]["days_before"]
    d0, d1 = outlook["dates"][0], outlook["dates"][-1]
    sites = {s: s for s in cfg["sites"]}
    svg = charts.longterm_chart(outlook, sites, days_before, f"lt-{slug}",
                                vis["airmass_max"], vis["moon_min_sep"],
                                trails={s: _trail_arcsec(cfg, s) for s in cfg["sites"]},
                                binning=cfg["exposure"]["binning"])
    keys = "".join(f'<li><span class="key key-site{k + 1}"></span>{escape(s)}</li>'
                   for k, s in enumerate(sites))
    return f"""<section>
<h2>Outlook {d0:%d %b %Y} → {d1:%d %b %Y}</h2>
<p class="sub">One value per night. Hours from a daily geocentric ephemeris (planning accuracy);
other values at 00:00 UT. Hover for values.</p>
<ul class="legend">{keys}<li><span class="key key-moonwarn"></span>{escape(_moon_rule(vis))} while observable</li><li><span class="key key-ink"></span>r</li><li><span class="key key-ink-dash"></span>Δ</li></ul>
<div class="chart-wrap"><div class="chart-inner">{svg}<div class="tip" hidden></div></div></div>
</section>"""


def _table(kind, df, slugs, vis):
    cols = [c for c in TABLE_COLUMNS[kind] if c in df.columns]
    head = "".join(f'<th scope="col">{escape(c)}</th>' for c in cols)
    rows = []
    for index, row in df.iterrows():
        cells = []
        for c in cols:
            t = _text(row.get(c))
            if c == "Name":
                cells.append(f'<td><a href="targets/{slugs[index]}.html">{escape(t)}</a></td>')
            elif c.startswith("Visi"):
                cells.append(f'<td data-v="{_visi_sort_key(t)}">{escape(t)}</td>')
            elif c == "Moon":  # sort by elongation
                elong = _moon_values(t)[0]
                cells.append(_moon_cell(t, vis, "td", f' data-v="{"" if elong is None else elong}"'))
            else:
                cls = ' class="note"' if c == "Note" else ""
                cells.append(f"<td{cls}>{escape(t)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="table-wrap"><table class="sortable"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def build_site(out, cfg, night, kinds, moons, generated, with_finder=True, with_long_term=True):
    """kinds: {kind: (df, {row index: {site: eph}})}; moons: {site: moon eph}."""
    out = Path(out)
    (out / "targets").mkdir(parents=True, exist_ok=True)
    vis = cfg["visibility"]
    inactive = {s.lower() for s in cfg["site"]["inactive_status"]}

    all_slugs, overview_rows = {}, {site: [] for site in cfg["sites"]}
    used, pages, finder_tasks, lt_tasks = set(), [], [], []
    for kind, (df, ephs) in kinds.items():
        slugs = {}
        for index, row in df.iterrows():
            slug = slugify(row["Name"])
            while slug in used:
                slug += "-2"
            used.add(slug)
            slugs[index] = slug
            eph = ephs.get(index)
            pages.append((kind, row, eph, slug))
            if eph is not None:
                hid = (targets.horizons_id(row["Name"], row.get("Number"))
                       if kind == "asteroids" else _text(row["Name"]))
                lt_tasks.append({"slug": slug, "name": _text(row["Name"]), "hid": hid,
                                 "comet": kind == "comets"})

            if eph is None or _text(row.get("Status")).lower() in inactive:
                continue
            mag_col = "APmag" if kind == "asteroids" else "Tmag"
            mag = _text(row.get(mag_col))
            for site in cfg["sites"]:
                win = visibility.window(eph[site], vis["airmass_max"], vis["min_hours"][kind])
                if win is None:
                    continue
                finder_tasks.append({"slug": slug, "site": site, "name": _text(row["Name"]),
                                     "ids": {_text(row["Name"]), _text(row.get("Number"))} - {""},
                                     "eph": eph[site], "win": win})
                _, close, closest, _ = _moon_close(eph[site], moons[site], vis, win)
                label = f"{'V' if kind == 'asteroids' else 'T'} {mag}" if mag else ""
                tip = (f"{_text(row['Name'])} · {win[0]:%H:%M}–{win[1]:%H:%M} UT"
                       f" · {mag_col} {mag} · Moon {_text(row.get('Moon'))}")
                if close:
                    label = f"{label} · ☾ {closest:.0f}°".lstrip(" ·")
                    tip += (f" · Moon within {vis['moon_min_sep']}° "
                            + ", ".join(f"{a:%H:%M}–{b:%H:%M}" for a, b in close) + " UT")
                overview_rows[site].append({
                    "name": _text(row["Name"]), "href": f"targets/{slug}.html", "win": win,
                    "mag": label, "tip": tip, "moon": close,
                })
        all_slugs[kind] = slugs

    # finder charts (active targets observable tonight), then the target pages
    finders = {}
    if with_finder and finder_tasks:
        print(f"Building {len(finder_tasks)} finder charts...")
        finders = finder.build_all(finder_tasks, cfg, out / "finder")
    outlooks = {}
    if with_long_term and lt_tasks:
        print(f"Building {len(lt_tasks)} long-term outlooks...")
        outlooks = longterm.build_all(lt_tasks, cfg, night)
    for kind, row, eph, slug in pages:
        page_finders = {site: html for (sl, site), html in finders.items() if sl == slug}
        (out / "targets" / f"{slug}.html").write_text(
            _target_page(kind, row, eph, moons, cfg, slug, generated, night, page_finders,
                         outlooks.get(slug)))

    sections = []
    for site in cfg["sites"]:
        label = cfg["site"]["labels"].get(site, site)
        rows = overview_rows[site]
        if rows:
            chart = (f'<ul class="legend"><li><span class="key key-bar"></span>observable</li>'
                     f'<li><span class="key key-moonwarn"></span>{escape(_moon_rule(vis))} '
                     f'(☾ closest distance)</li></ul>'
                     f'<div class="chart-wrap"><div class="chart-inner">'
                     f'{charts.overview_chart(rows, moons[site], f"ov-{site}")}</div></div>'
                     f'<p class="sub">Active targets (status not {", ".join(sorted(inactive))}) '
                     f'with a window of at least {vis["min_hours"]["asteroids"]} h (asteroids) or '
                     f'{vis["min_hours"]["comets"]} h (comets). Bars: airmass &lt; {vis["airmass_max"]}, '
                     f'astronomical twilight or darker. Background: daylight → twilight → night.</p>')
        else:
            chart = "<p>No active target observable tonight.</p>"
        sections.append(f"<section><h2>Tonight from {escape(label)}</h2>{chart}</section>")

    tables = "".join(
        f"<section><h2>{TITLES[kind]}</h2><p class=\"sub\">Click a column header to sort.</p>"
        f"{_table(kind, df, all_slugs[kind], vis)}</section>"
        for kind, (df, _) in kinds.items())

    body = f"""<h1>TRAPPIST schedule</h1>
<p class="sub">Night of {night:%d %b} → {night + timedelta(1):%d %b %Y}</p>
{''.join(sections)}
{tables}"""
    (out / "index.html").write_text(_page("TRAPPIST schedule", body, "", generated))

    assets = Path(__file__).parent / "assets"
    for f in ["site.css", "site.js"]:
        (out / f).write_text((assets / f).read_text())
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    (out / ".nojekyll").write_text("")
    return {kind: slugs for kind, slugs in all_slugs.items()}
