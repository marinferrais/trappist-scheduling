# TRAPPIST scheduling

Daily update of asteroid and comet visibility (TRAPPIST-North Z53, TRAPPIST-South I40),
magnitude, phase angle, Moon and rate in the scheduling Google Sheet.

## Run locally

```bash
pip install -r requirements.txt
python -m trapsched update-sheet --dry-run              # compute only, CSVs in build/
python -m trapsched update-sheet --targets 161P Lugh    # a few targets, writes the sheet
python -m trapsched update-sheet                        # full update
```

Options: `--kinds asteroids|comets`, `--date YYYY-MM-DD` (night starting that day),
`--credentials key.json` (or set `$GCP_SA_KEY` to the key's JSON text).
Settings (sites, airmass limit, sheet ids) are in `config.yaml`.

Only the computed columns are written. Rows are matched by `Name`, so edits made in the
sheet during a run are kept. If a target fails, it is skipped, its cells keep their old
values, and the command exits with code 1 once all other targets are done.

## GitHub Actions

`.github/workflows/daily.yml` runs every day at 07:00 UTC. It can also be started by hand
(Actions → Daily schedule update → Run workflow, dry run by default). A failed run sends
GitHub's notification e-mail.

Setup (Settings → Secrets and variables → Actions → New repository secret):
- `GCP_SA_KEY`: the full contents of the service-account key `credentials.json`
- `SPREADSHEET_ID`: the id of the scheduling Google Sheet

For local runs, put `spreadsheet_id: ...` in `config.local.yaml`. Neither the key nor
`config.local.yaml` is committed (see `.gitignore`).

## Tests

```bash
pytest tests
```

The legacy script `TRAPP_ast_scheduling.py` is kept until the new pipeline has run in
production.
