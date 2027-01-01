import duckdb
import pytest

from pr_triage.compare_platforms import compare, differences
from pr_triage.load_texts import check_not_fewer, export
from pr_triage.opening_text import save


def tables(first, second):
    con = duckdb.connect()
    con.execute(f"CREATE TABLE here AS {first}; CREATE TABLE there AS {second}")
    return {k: v for k, v in differences(con, "here", "there").items() if v}


def test_equal_tables_have_no_difference():
    assert tables("SELECT 1 pr_id, (0.1 + 0.2)::DOUBLE share, 'a' word", "SELECT 1.0 PR_ID, 0.3::FLOAT8 SHARE, 'a' WORD") == {}


def test_every_kind_of_difference_counts():
    one = "SELECT 1 pr_id, 0.5::DOUBLE share, 'a' word UNION ALL SELECT 2, NULL, 'b' UNION ALL SELECT 3, 1, 'c'"
    two = "SELECT 1 pr_id, 0.6 share, NULL word UNION ALL SELECT 2, 0, 'b' UNION ALL SELECT 4, 1, 'c'"
    assert tables(one, two) == {"rows on one side only": 2, "share": 2, "word": 1}


def test_large_numbers_must_be_equal():
    assert tables("SELECT 1 pr_id, 1000000000 a", "SELECT 1 pr_id, 1000000900.0 a") == {"a": 1}
    assert tables("SELECT 1 pr_id, 100.0::DOUBLE AS days", "SELECT 1 pr_id, 100.00001157::DOUBLE AS days") == {"days": 1}


def test_fewer_texts_do_not_replace_the_copy():
    class Cursor:
        def execute(self, statement):
            return self

        def fetchall(self):
            return [("OPENING_TEXT",)]

        def fetchone(self):
            return (5,)

    check_not_fewer(Cursor(), 5)
    with pytest.raises(SystemExit):
        check_not_fewer(Cursor(), 4)


def test_other_columns_stop_the_comparison():
    with pytest.raises(SystemExit):
        tables("SELECT 1 pr_id, 2 a", "SELECT 1 pr_id, 2 b")


def test_the_same_pr_twice_stops_the_export(tmp_path):
    save(tmp_path / "in", [(1, "found", "t", "b", False), (2, "not found", None, None, None)])
    assert export(tmp_path / "in", tmp_path / "out") == 2
    save(tmp_path / "in", [(1, "found", "t", "b", False)])
    with pytest.raises(SystemExit):
        export(tmp_path / "in", tmp_path / "again")


def test_two_tables_after_each_other():
    con = duckdb.connect()
    for name in ("a", "b"):
        con.execute(f"CREATE TABLE {name} AS SELECT 1 pr_id, TIMESTAMP '2025-01-01' opened_at")
        found = compare(con.sql(f"SELECT * FROM {name}").to_arrow_table(), con.sql(f"SELECT * FROM {name}").to_arrow_table())
        assert sum(found.values()) == 0
