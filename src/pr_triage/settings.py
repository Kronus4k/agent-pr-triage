"""Shared settings. The label settings live in dbt/dbt_project.yml, so SQL and Python cannot differ."""
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
_VARS = yaml.safe_load((ROOT / "dbt" / "dbt_project.yml").read_text())["vars"]

LABEL_WINDOW_DAYS: int = _VARS["label_window_days"]
DATASET_CUTOFF: str = _VARS["dataset_cutoff"]

# AIDev v5, also published as hao-li/AIDev-7.6M. The commit is pinned, so every run reads the same files.
RELEASE = "hao-li/AIDev"
REVISION = "3fccb4d798f135825573f035c18aa7ab3241262a"
