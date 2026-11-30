"""Command line entry point: `python -m trapsched update-sheet [...]`."""

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from . import sheet, update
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


def update_sheet(args):
    cfg = load_config(args.config)
    night = date.fromisoformat(args.date) if args.date else date.today()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    gc = sheet.client(args.credentials)
    failed = []
    for kind in args.kinds:
        func, columns = KINDS[kind]
        ws = sheet.worksheet(gc, cfg["spreadsheet_id"], cfg["sheets"][kind]["gid"])
        df = _prepare(sheet.read(ws), kind)
        if args.targets:
            df = df[df["Name"].isin(args.targets)].copy()
        keys = list(df["Name"].fillna(""))

        print(f"--- {kind}: {len(df)} targets, night of {night} ---")
        df, errors = func(df, cfg, night)
        failed += [f"{kind}: {e}" for e in errors]

        df.to_csv(out / f"schedule_{kind}.csv", index=False)
        if args.dry_run:
            print(f"Dry run: not writing to the sheet ({out / f'schedule_{kind}.csv'})")
        else:
            skipped = sheet.write_columns(ws, df, columns, keys)
            if skipped:
                print(f"Rows not matched in the sheet (skipped): {skipped}")

    print(f"Schedule update done at: {datetime.now()}")
    if failed:
        print("Targets that failed:\n  " + "\n  ".join(failed))
        return 1  # non-zero exit -> GitHub Actions failure e-mail
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="trapsched")
    sub = p.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("update-sheet", help="update visibilities in the Google Sheet")
    u.add_argument("--config", help="config.yaml path")
    u.add_argument("--credentials", default="credentials.json",
                   help="service-account key file (ignored if $GCP_SA_KEY is set)")
    u.add_argument("--kinds", nargs="+", choices=list(KINDS), default=list(KINDS))
    u.add_argument("--targets", nargs="+", help="only these sheet names (testing)")
    u.add_argument("--date", help="night to compute, YYYY-MM-DD (default: today)")
    u.add_argument("--out", default="build", help="output directory for CSV copies")
    u.add_argument("--dry-run", action="store_true", help="compute only, do not write the sheet")
    u.set_defaults(func=update_sheet)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
