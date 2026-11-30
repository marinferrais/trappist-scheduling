"""Compute the daily sheet values for asteroids and comets.

Each target is processed independently: a failure on one target is logged
and recorded, its cells keep their previous values, and the run continues.
"""

import traceback
from datetime import date

import numpy as np
from astropy.time import Time

from . import ephem, targets, visibility

ASTEROID_COLUMNS = ["Name", "Number", "Period Test", "Visi TN", "Visi TS",
                    "APmag", "Phase Angle", "Moon", "Rate"]
COMET_COLUMNS = ["Visi TN", "Visi TS", "Tmag", "Nmag", "Phase Angle", "r",
                 "delta", "Moon", "Rate"]


def _night_ephemerides(hid, cfg, night, comet):
    """{site: night ephemeris table} for one target."""
    epochs = ephem.night_epochs(night, cfg["visibility"]["step"])
    return {site: ephem.query(hid, s["code"], epochs, comet=comet)
            for site, s in cfg["sites"].items()}


def _fill_common(df, index, ephs, cfg, night, comet):
    """Visibility windows + values at 23:59 UT at the reference site."""
    vis = cfg["visibility"]
    min_h = vis["min_hours"]["comets" if comet else "asteroids"]
    for site, eph in ephs.items():
        win = visibility.window(eph, vis["airmass_max"], min_h)
        df.at[index, f"Visi {site}"] = visibility.format_window(win)

    eph = ephs[cfg["reference_site"]]
    i = ephem.row_nearest(eph, Time(f"{night.isoformat()}T23:59").jd)
    row = eph[i]
    df.at[index, "Phase Angle"] = round(float(row["alpha"]), 1)
    df.at[index, "Moon"] = (f"{float(row['lunar_elong']):.0f}°".rjust(3) + " / "
                            + f"{float(row['lunar_illum']):.0f}%".rjust(3))
    df.at[index, "Rate"] = round(np.hypot(float(row["RA_rate"]),
                                          float(row["DEC_rate"])) / 60, 1)
    return row


def update_asteroids(df, cfg, night=None):
    """Fill the asteroid rows. Returns (df, failed names, {row index: {site: eph}})."""
    night = night or date.today()
    errors, all_ephs = [], {}
    for index, r in df.iterrows():
        try:
            name, number = targets.identify(r["Name"], r["Number"])
            df.at[index, "Name"] = name
            df.at[index, "Number"] = number

            per = targets.period_summary(name)
            if per is not None:
                df.at[index, "Period Test"] = per

            hid = targets.horizons_id(name, number)
            ephs = _night_ephemerides(hid, cfg, night, comet=False)
            all_ephs[index] = ephs
            row = _fill_common(df, index, ephs, cfg, night, comet=False)
            mag = row["V"] if "V" in row.colnames else row["Tmag"]
            df.at[index, "APmag"] = round(float(mag), 1)
        except Exception as e:
            print(f"ERROR asteroid {r['Name']}: {e}")
            traceback.print_exc()
            errors.append(str(r["Name"]))
    return df, errors, all_ephs


def update_comets(df, cfg, night=None):
    """Fill the comet rows. Returns (df, failed names, {row index: {site: eph}})."""
    night = night or date.today()
    errors, all_ephs = [], {}
    for index, r in df.iterrows():
        try:
            ephs = _night_ephemerides(r["Name"], cfg, night, comet=True)
            all_ephs[index] = ephs
            row = _fill_common(df, index, ephs, cfg, night, comet=True)
            df.at[index, "Tmag"] = round(float(row["Tmag"]), 1)
            nmag = np.ma.filled(np.ma.asarray(row["Nmag"], dtype=float), np.nan)
            if np.isfinite(nmag):
                df.at[index, "Nmag"] = round(float(nmag), 1)
            df.at[index, "r"] = round(float(row["r"]), 2)
            df.at[index, "delta"] = round(float(row["delta"]), 2)
        except Exception as e:
            print(f"ERROR comet {r['Name']}: {e}")
            traceback.print_exc()
            errors.append(str(r["Name"]))
    return df, errors, all_ephs
