"""The fixed list of repositories for the replay test."""
import csv

from pr_triage.settings import ROOT


def replay_repositories() -> list[str]:
    with (ROOT / "models" / "live_repositories.csv").open() as file:
        return [row["repository"].lower() for row in csv.DictReader(file)]
