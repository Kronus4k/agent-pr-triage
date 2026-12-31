import duckdb
import pytest

from pr_triage.data_check import markdown, window_table
from pr_triage.settings import LABEL_WINDOW_DAYS

CUTOFF = "2026-04-01 00:00:00"


@pytest.fixture
def con():
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.execute("CREATE TABLE prs(opened_at TIMESTAMPTZ, merged_at TIMESTAMPTZ)")
    return con


def add(con, opened, merged):
    con.execute("INSERT INTO prs VALUES (?::TIMESTAMPTZ, ?::TIMESTAMPTZ)", [opened, merged])


def test_the_window_is_60_days():
    assert LABEL_WINDOW_DAYS == 60


def test_recent_prs_are_left_out_even_when_merged(con):
    add(con, "2026-03-20 00:00+00", "2026-03-21 00:00+00")
    add(con, "2026-03-20 00:00+00", None)
    assert window_table(con, "prs", 60, CUTOFF)[0] == 0


def test_the_last_allowed_opening_moment(con):
    add(con, "2026-01-31 00:00:00+00", None)
    add(con, "2026-01-31 00:00:01+00", None)
    assert window_table(con, "prs", 60, CUTOFF)[0] == 1


def test_a_late_merge_counts_as_not_merged(con):
    add(con, "2025-10-01 00:00+00", "2025-10-02 00:00+00")
    add(con, "2025-10-01 00:00+00", "2025-11-30 00:00:00+00")  # exactly 60 days: in time
    add(con, "2025-10-01 00:00+00", "2025-11-30 00:00:01+00")  # one second late
    add(con, "2025-10-01 00:00+00", None)
    assert window_table(con, "prs", 60, CUTOFF) == (4, 0.5, 1)


def test_markdown_formats_numbers():
    assert "| a | 1,200 | 12.5% |" in markdown(["x", "y", "z"], [("a", 1200, 0.125)])
