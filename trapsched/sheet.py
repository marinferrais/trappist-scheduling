"""Google Sheet I/O with a service account (gspread).

Reading goes through the service account, so the sheet no longer needs a
public link. Writing only touches the computed columns, and rows are matched
by their key (Name) as read at the start of the run, so rows or columns that
colleagues edit, insert or reorder meanwhile are not overwritten.
"""

import csv
import io
import json
import os

import gspread
import numpy as np
import pandas as pd
from gspread.utils import rowcol_to_a1

DTYPE = {"Number": "Int64", "Name": str, "Type": str, "Project": str,
         "Priority": str, "Status": str, "Processing": str, "Note": str,
         "Period": str, "Visi TN": str, "Visi TS": str, "APmag": float,
         "Phase Angle": float, "Moon": str, "Rate": float, "Coverage": str,
         "Period Test": str}


def client(credentials_file=None):
    """Service-account client, from $GCP_SA_KEY (JSON text) or a key file."""
    key = os.environ.get("GCP_SA_KEY")
    if key:
        return gspread.service_account_from_dict(json.loads(key))
    return gspread.service_account(filename=credentials_file)


def worksheet(gc, spreadsheet_id, gid):
    return gc.open_by_key(spreadsheet_id).get_worksheet_by_id(int(gid))


def read(ws):
    """Worksheet -> DataFrame, parsed like the former CSV export."""
    values = ws.get_all_values()
    header = values[0]
    keep = [i for i, h in enumerate(header) if h.strip()]
    buf = io.StringIO()
    writer = csv.writer(buf)
    for row in values:
        row = row + [""] * (len(header) - len(row))
        writer.writerow([row[i] for i in keep])
    buf.seek(0)
    cols = [header[i] for i in keep]
    return pd.read_csv(buf, dtype={k: v for k, v in DTYPE.items() if k in cols})


def _cell(value):
    """Python value suitable for the Sheets API (RAW input)."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    if isinstance(value, np.generic):
        return value.item()
    return value


def _runs(rows):
    """Split sorted sheet row numbers into contiguous (start, end) runs."""
    runs, start, prev = [], None, None
    for r in rows:
        if start is None:
            start = prev = r
        elif r == prev + 1:
            prev = r
        else:
            runs.append((start, prev))
            start = prev = r
    if start is not None:
        runs.append((start, prev))
    return runs


def write_columns(ws, df, columns, keys, key_col="Name", value_input_option="RAW"):
    """Write `columns` of `df` back to the sheet.

    `keys[i]` is the original key of df row i (as read at the start).
    Use value_input_option="USER_ENTERED" for formulas (e.g. =HYPERLINK).
    Returns the list of keys that could not be matched (skipped).
    """
    values = ws.get_all_values()
    header = values[0]
    key_idx = header.index(key_col)
    sheet_keys = [row[key_idx] if key_idx < len(row) else "" for row in values[1:]]

    # map df row -> sheet row number (1-based, header is row 1); skip duplicates
    target_rows, skipped = {}, []
    for i, k in enumerate(keys):
        hits = [j for j, sk in enumerate(sheet_keys) if sk == k]
        if len(hits) == 1:
            target_rows[i] = hits[0] + 2
        else:
            skipped.append(k)

    by_row = sorted(target_rows.items(), key=lambda x: x[1])
    row_to_df = {r: i for i, r in by_row}
    updates = []
    for col in columns:
        if col not in header:
            print(f"Column '{col}' not found in sheet, skipping")
            continue
        c = header.index(col) + 1
        for start, end in _runs([r for _, r in by_row]):
            data = [[_cell(df.iloc[row_to_df[r]][col])] for r in range(start, end + 1)]
            updates.append({"range": f"{rowcol_to_a1(start, c)}:{rowcol_to_a1(end, c)}",
                            "values": data})
    if updates:
        ws.batch_update(updates, value_input_option=value_input_option)
    return skipped
