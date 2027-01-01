import duckdb
import pytest

from pr_triage import compare_platforms as platforms
from pr_triage.compare_platforms import differences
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


@pytest.mark.parametrize("change, stops", [(0, False), (1, True)])
def test_the_whole_comparison(tmp_path, monkeypatch, capsys, change, stops):
    """A second DuckDB file plays the part of Snowflake."""
    def fill(name, value):
        with duckdb.connect(str(tmp_path / name)) as con:
            con.execute("CREATE SCHEMA raw; CREATE SCHEMA features")
            for table in platforms.RAW:
                con.execute(f"CREATE TABLE raw.{table} AS SELECT 1 id")
            for table in platforms.TABLES:
                con.execute(f"CREATE TABLE features.{table} AS SELECT 1 pr_id, TIMESTAMP '2025-01-01' opened_at, {value} v")

    class Snowflake:
        con = duckdb.connect()

        def cursor(self):
            return self

        def execute(self, query):
            self.query = query
            return self

        def fetchone(self):
            return self.con.execute(self.query).fetchall()[0]

        def fetch_arrow_all(self):
            return self.con.sql(self.query).to_arrow_table()

    fill("here.duckdb", 5)
    fill("there.duckdb", 5 + change)
    Snowflake.con.execute(f"ATTACH '{tmp_path}/there.duckdb' AS there (READ_ONLY); USE there")
    monkeypatch.setenv("PR_TRIAGE_DUCKDB", str(tmp_path / "here.duckdb"))
    monkeypatch.setattr(platforms, "connect", Snowflake)
    monkeypatch.setattr(platforms, "check_guard", lambda con: None)
    if stops:
        with pytest.raises(SystemExit, match="do not agree"):
            platforms.main()
        assert "{'v': 1}" in capsys.readouterr().out
    else:
        platforms.main()
        assert "features.pr_text_features | 1 | 1 | 3 | none" in capsys.readouterr().out
