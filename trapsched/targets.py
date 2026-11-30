"""Asteroid identification and spin periods via rocks (SsODNet)."""

import pandas as pd
import rocks


def identify(name, number):
    """Return (name, number) as resolved by rocks; keep the sheet name if unknown."""
    try:
        resolved = rocks.id(name)
    except ValueError:
        resolved = rocks.id(number)
    if resolved[0] is None:
        resolved = (name, resolved[1])
    return resolved


def horizons_id(name, number):
    """Identifier used for Horizons: number when known, else name."""
    if number is not None and not pd.isna(number):
        return str(int(number))
    return str(name)


def period_summary(name):
    """Compact string with all SsODNet spin periods, or None if no entry."""
    try:
        ast = rocks.Rock(name, datacloud="spins")
        out = ""
        for _, obs in ast.spins.iterrows():
            out += (f"{obs.period:>6} +-  {obs.err_period:>6} "
                    f"{str(obs.period_flag):>6} - {obs.shortbib} -- ")
        return out
    except Exception:
        print(f"No spin entry for {name}")
        return None
