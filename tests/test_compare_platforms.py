import duckdb
import pytest

from pr_triage.compare_platforms import differences
from pr_triage.load_texts import export
from pr_triage.opening_text import save


def tables(first, second):
    con = duckdb.connect()
    con.execute(f"CREATE TABLE here AS {first}; CREATE TABLE there AS {second}")
    return {k: v for k, v in differences(con, "here", "there").items() if v}


def test_equal_tables_have_no_difference():
    assert tables("SELECT 1 pr_id, 0.1 + 0.2 share, 'a' word", "SELECT 1.0 PR_ID, 0.3::FLOAT8 SHARE, 'a' WORD") == {}


def test_every_kind_of_difference_counts():
    one = "SELECT 1 pr_id, 0.5 share, 'a' word UNION ALL SELECT 2, NULL, 'b' UNION ALL SELECT 3, 1, 'c'"
    two = "SELECT 1 pr_id, 0.6 share, NULL word UNION ALL SELECT 2, 0, 'b' UNION ALL SELECT 4, 1, 'c'"
    assert tables(one, two) == {"rows on one side only": 2, "share": 2, "word": 1}


def test_other_columns_stop_the_comparison():
    with pytest.raises(SystemExit):
        tables("SELECT 1 pr_id, 2 a", "SELECT 1 pr_id, 2 b")


def test_the_same_pr_twice_stops_the_export(tmp_path):
    save(tmp_path / "in", [(1, "found", "t", "b", False), (2, "not found", None, None, None)])
    assert export(tmp_path / "in", tmp_path / "out") == 2
    save(tmp_path / "in", [(1, "found", "t", "b", False)])
    with pytest.raises(SystemExit):
        export(tmp_path / "in", tmp_path / "again")
