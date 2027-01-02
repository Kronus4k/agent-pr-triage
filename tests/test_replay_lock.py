"""The locked model must not change between its lock and Replay 2."""
import hashlib
import json
import re

from pr_triage.replay_model import CHOICE, LOCKED, read_locked
from pr_triage.settings import ROOT

SHA256 = "418efb5b4a9c1dda59cdb94b985a12bbca047563a603fcdd044d3d6015ad7162"


def test_the_model_file_is_the_locked_one():
    assert hashlib.sha256(LOCKED.read_bytes()).hexdigest() == SHA256


def test_the_model_has_the_chosen_settings_and_no_later_pr():
    saved, chosen = read_locked().saved, json.loads(CHOICE.read_text())
    assert {name: saved[name] for name in chosen} == chosen
    assert saved["last_opened"] < "2026-01-31"


def test_replay_2_uses_the_code_of_replay_1():
    workflow = (ROOT / ".github" / "workflows" / "replay.yml").read_text()
    assert re.findall(r"env.REPLAY == '2' && '([0-9a-f]{40})'", workflow) == ["a6c15774d08597169f01a8578a68dad1b9d3dcc4"]
