import duckdb
import pytest
from test_load_raw import FakeCursor

from pr_triage import store_replay as sr


class Snowflake:
    def __init__(self, columns="1 pr_id, 0.5 score", lie=0):
        self.con, self.columns, self.lie = duckdb.connect(), columns, lie

    def execute(self, query):
        self.query = query
        return self

    def fetch_arrow_all(self, force_return_table):
        return self.con.sql(f"SELECT {self.columns}").to_arrow_table()

    def fetchone(self):
        return (1 + self.lie,)


def test_the_export_writes_every_table(tmp_path):
    sr.export(Snowflake(), tmp_path, "1")
    assert {f.name for f in tmp_path.iterdir()} == {
        "features_pr_features.parquet", "features_pr_text_features.parquet", "intermediate_int_labels.parquet",
        "raw_opening_text.parquet", "raw_replay_1_prs.parquet", "raw_replay_1_scores.parquet", "raw_replay_1_endings.parquet"}


def test_lost_rows_stop_the_export(tmp_path):
    with pytest.raises(SystemExit):
        sr.export(Snowflake(lie=1), tmp_path, "1")


def test_an_unfinished_replay_does_not_connect(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, "ROOT", tmp_path)
    monkeypatch.setattr(sr, "connect", lambda: pytest.fail("connected"))
    monkeypatch.setattr(sr.sys, "argv", ["x", "load", "1"])
    with pytest.raises(SystemExit, match="not finished"):
        sr.main()


def test_the_load_uses_every_column(tmp_path):
    with duckdb.connect() as con:
        for name in sr.FILES:
            con.execute(f"COPY (SELECT 1 a) TO '{tmp_path}/{name}.parquet'")
    cursor = FakeCursor(rows=1)
    sr.load_replay(cursor, tmp_path, "1")
    copies = [s for s in cursor.statements if s.startswith("COPY")]
    assert len(copies) == 3
    assert all(f'$1:"{column}"' in copies[0] for column in sr.PRS)
    assert all(f'$1:"{column}"' in copies[1] for column in sr.SCORES)
