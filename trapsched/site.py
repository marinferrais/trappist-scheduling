"""Static website: tonight's overview + one page per target."""

import re
from datetime import timedelta
from html import escape
from pathlib import Path

import pandas as pd

from . import charts, finder, visibility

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


def _target_page(kind, row, ephs, moons, cfg, slug, generated, night, finders):
    name = _text(row["Name"])
    number = _text(row.get("Number")) if kind == "asteroids" else ""
    heading = f"({number}) {name}" if number else name
    vis = cfg["visibility"]
    min_h = vis["min_hours"][kind]

    facts = "".join(
        f"<div><dt>{escape(c)}</dt><dd>{escape(_text(row.get(c)))}"
        f"{UNITS.get(c, '') if _text(row.get(c)) else ''}</dd></div>"
        for c in FACTS[kind] if c in row.index and _text(row.get(c)))

    sections = []
    for site, s in cfg["sites"].items():
        label = cfg["site"]["labels"].get(site, site)
        visi = _text(row.get(f"Visi {site}")) or "-"
        if ephs is None or site not in ephs:
            sections.append(f"<section><h2>{escape(label)}</h2><p>No ephemeris (query failed).</p></section>")
            continue
        win = visibility.window(ephs[site], vis["airmass_max"], min_h)
        svg = charts.altitude_chart(name, ephs[site], moons[site], win, vis["airmass_max"],
                                    f"alt-{slug}-{site}")
        status = f"Observable {visi} UT" if visi != "-" else "Not observable tonight"
        sections.append(f"""<section>
<h2>{escape(label)}</h2>
<p class="sub">{escape(status)} (airmass &lt; {vis['airmass_max']}, astronomical twilight or darker)</p>
<ul class="legend"><li><span class="key key-target"></span>{escape(name)}</li><li><span class="key key-moon"></span>Moon</li><li><span class="key key-win"></span>observable</li></ul>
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
{extra}"""
    return _page(f"{name} · TRAPPIST", body, "../", generated)


def _table(kind, df, slugs):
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
                m = re.match(r"\s*(\d+)", t)
                cells.append(f'<td data-v="{m[1] if m else ""}">{escape(t)}</td>')
            else:
                cls = ' class="note"' if c == "Note" else ""
                cells.append(f"<td{cls}>{escape(t)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="table-wrap"><table class="sortable"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def build_site(out, cfg, night, kinds, moons, generated, with_finder=True):
    """kinds: {kind: (df, {row index: {site: eph}})}; moons: {site: moon eph}."""
    out = Path(out)
    (out / "targets").mkdir(parents=True, exist_ok=True)
    vis = cfg["visibility"]
    inactive = {s.lower() for s in cfg["site"]["inactive_status"]}

    all_slugs, overview_rows = {}, {site: [] for site in cfg["sites"]}
    used, pages, finder_tasks = set(), [], []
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
                overview_rows[site].append({
                    "name": _text(row["Name"]), "href": f"targets/{slug}.html", "win": win,
                    "mag": f"{'V' if kind == 'asteroids' else 'T'} {mag}" if mag else "",
                    "tip": (f"{_text(row['Name'])} · {win[0]:%H:%M}–{win[1]:%H:%M} UT"
                            f" · {mag_col} {mag} · Moon {_text(row.get('Moon'))}"),
                })
        all_slugs[kind] = slugs

    # finder charts (active targets observable tonight), then the target pages
    finders = {}
    if with_finder and finder_tasks:
        print(f"Building {len(finder_tasks)} finder charts...")
        finders = finder.build_all(finder_tasks, cfg, out / "finder")
    for kind, row, eph, slug in pages:
        page_finders = {site: html for (sl, site), html in finders.items() if sl == slug}
        (out / "targets" / f"{slug}.html").write_text(
            _target_page(kind, row, eph, moons, cfg, slug, generated, night, page_finders))

    sections = []
    for site in cfg["sites"]:
        label = cfg["site"]["labels"].get(site, site)
        rows = overview_rows[site]
        if rows:
            chart = (f'<div class="chart-wrap"><div class="chart-inner">'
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
        f"{_table(kind, df, all_slugs[kind])}</section>"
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
