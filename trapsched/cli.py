"""Command line entry point.

    python -m trapsched update-sheet [...]   # Google Sheet only
    python -m trapsched daily [...]          # Google Sheet + static website
"""

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import ephem, sheet, site, update
from .config import load_config

KINDS = {
    "asteroids": (update.update_asteroids, update.ASTEROID_COLUMNS),
    "comets": (update.update_comets, update.COMET_COLUMNS),
}


def _prepare(df, kind):
    """Same NaN handling as the original load_table."""
    blank = ["Processing", "Note", "Priority"] + (["Coverage"] if kind == "asteroids" else ["Nmag"])
    blank = [c for c in blank if c in df.columns]
    df[blank] = df[blank].fillna("")
    df[["Visi TN", "Visi TS"]] = df[["Visi TN", "Visi TS"]].fillna("-")
    return df


def run(args, build_site=False):
    cfg = load_config(args.config)
    night = date.fromisoformat(args.date) if args.date else date.today()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    gc = sheet.client(args.credentials)
    failed, results = [], {}
    for kind in args.kinds:
        func, columns = KINDS[kind]
        ws = sheet.worksheet(gc, cfg["spreadsheet_id"], cfg["sheets"][kind]["gid"])
        df = _prepare(sheet.read(ws), kind)
        if args.targets:
            df = df[df["Name"].isin(args.targets)].copy()
        keys = list(df["Name"].fillna(""))

        print(f"--- {kind}: {len(df)} targets, night of {night} ---")
        df, errors, ephs = func(df, cfg, night)
        failed += [f"{kind}: {e}" for e in errors]
        results[kind] = (df, ephs, ws, keys, columns)

        df.to_csv(out / f"schedule_{kind}.csv", index=False)
        if args.dry_run:
            print(f"Dry run: not writing to the sheet ({out / f'schedule_{kind}.csv'})")
        else:
            skipped = sheet.write_columns(ws, df, columns, keys)
            if skipped:
                print(f"Rows not matched in the sheet (skipped): {skipped}")

    if build_site:
        epochs = ephem.night_epochs(night, cfg["visibility"]["step"])
        moons = {s: ephem.query_moon(c["code"], epochs) for s, c in cfg["sites"].items()}
        slugs = site.build_site(out / "site", cfg, night,
                                {k: (r[0], r[1]) for k, r in results.items()},
                                moons, datetime.now(timezone.utc),
                                with_finder=not args.no_finder,
                                with_long_term=not args.no_long_term)
        print(f"Website written to {out / 'site'}")

        # optional "Page" column in the sheet: link to each target's page
        if not args.dry_run:
            base = cfg["site"]["base_url"].rstrip("/") + "/targets/"
            for kind, (df, _, ws, keys, _) in results.items():
                df = df.copy()
                df["Page"] = [f'=HYPERLINK("{base}{slugs[kind][i]}.html","page")' for i in df.index]
                sheet.write_columns(ws, df, ["Page"], keys, value_input_option="USER_ENTERED")

    print(f"Schedule update done at: {datetime.now()}")
    if failed:
        print("Targets that failed:\n  " + "\n  ".join(failed))
        return 1  # non-zero exit -> GitHub Actions failure e-mail
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="trapsched")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, helptext, with_site in [
        ("update-sheet", "update visibilities in the Google Sheet", False),
        ("daily", "update the Google Sheet and build the static website", True),
    ]:
        u = sub.add_parser(name, help=helptext)
        u.add_argument("--config", help="config.yaml path")
        u.add_argument("--credentials", default="credentials.json",
                       help="service-account key file (ignored if $GCP_SA_KEY is set)")
        u.add_argument("--kinds", nargs="+", choices=list(KINDS), default=list(KINDS))
        u.add_argument("--targets", nargs="+", help="only these sheet names (testing)")
        u.add_argument("--date", help="night to compute, YYYY-MM-DD (default: today)")
        u.add_argument("--out", default="build", help="output directory (CSVs, site/)")
        u.add_argument("--dry-run", action="store_true", help="compute only, do not write the sheet")
        u.add_argument("--no-finder", action="store_true", help="website without finder charts (faster)")
        u.add_argument("--no-long-term", action="store_true",
                       help="website without the long-term outlook on target pages (faster)")
        u.set_defaults(func=lambda a, s=with_site: run(a, build_site=s))

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
