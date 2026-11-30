"""Load the YAML configuration.

`config.yaml` is committed. Private values (the spreadsheet id) come from
`config.local.yaml` (git-ignored, for local runs) or from environment
variables (GitHub Actions secrets), which take precedence.
"""

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.yaml"
LOCAL_CONFIG = ROOT / "config.local.yaml"


def load_config(path=None):
    with open(path or DEFAULT_CONFIG) as f:
        cfg = yaml.safe_load(f)
    if LOCAL_CONFIG.exists():
        with open(LOCAL_CONFIG) as f:
            cfg.update(yaml.safe_load(f) or {})
    if os.environ.get("SPREADSHEET_ID"):
        cfg["spreadsheet_id"] = os.environ["SPREADSHEET_ID"]
    if not cfg.get("spreadsheet_id"):
        raise SystemExit("No spreadsheet id: set $SPREADSHEET_ID or add "
                         "'spreadsheet_id: ...' to config.local.yaml")
    return cfg
