import duckdb
import pytest

from pr_triage.load_raw import TABLES, export, load, load_statements
from pr_triage.warehouse import guard_problems, pick_warehouse

GOOD = {"size": "X-Small", "auto_suspend": 60, "resource_monitor": "LIMIT"}


class FakeCursor:
    """Records the statements and returns a fixed row count."""

    def __init__(self, rows):
        self.rows, self.statements = rows, []

    def execute(self, statement):
        self.statements.append(statement)
        return self

    def fetchone(self):
        return (self.rows,)


def test_a_safe_warehouse_passes():
    assert guard_problems(GOOD) == []


@pytest.mark.parametrize("change", [
    {"resource_monitor": None}, {"resource_monitor": "null"}, {"size": "Large"}, {"auto_suspend": 600},
    {"auto_suspend": None}, {"auto_suspend": 0}])
def test_an_unsafe_warehouse_stops_the_load(change):
    assert len(guard_problems(GOOD | change)) == 1


def test_a_missing_warehouse_stops_the_load():
    assert guard_problems({})


def test_later_values_are_not_loaded():
    for table in TABLES:
        assert not {"title", "body", "followers", "following"} & set(TABLES[table])


def test_a_wrong_row_count_keeps_the_old_table(tmp_path):
    cursor = FakeCursor(rows=9)
    with pytest.raises(SystemExit):
        load(cursor, "pull_request", tmp_path, expected=10)
    assert not any("CLONE" in s for s in cursor.statements)
    assert cursor.statements[-1] == "DROP TABLE IF EXISTS PULL_REQUEST__NEW"


def test_the_right_row_count_replaces_the_table(tmp_path):
    cursor = FakeCursor(rows=10)
    load(cursor, "pull_request", tmp_path, expected=10)
    assert "CLONE" in cursor.statements[-2]
    assert cursor.statements[-1] == "DROP TABLE IF EXISTS PULL_REQUEST__NEW"


def test_statements_name_every_column(tmp_path):
    copy = load_statements("repository", tmp_path)[-1]
    assert all(f'$1:"{column}"' in copy for column in TABLES["repository"])


def test_export_keeps_rows_without_a_repository(tmp_path):
    con = duckdb.connect()
    con.execute("""CREATE TABLE all_pull_request_file AS SELECT 1 id, 7 number, 'Devin' agent, 5 user_id, 'a' "user",
        'open' state, '2025-01-01T00:00:00Z' created_at, NULL::VARCHAR closed_at, NULL::VARCHAR merged_at,
        NULL::DOUBLE repo_id, 'u' repo_url, 'secret' title UNION ALL
        SELECT 2, 8, 'Devin', 5, 'a', 'open', '2025-01-01T00:00:00Z', NULL, NULL, 9007199254740991.0, 'u', 'x'""")
    assert export(con, "all_pull_request", tmp_path) == 2
    rows = con.execute(f"SELECT * FROM '{tmp_path}/all_pull_request/*.parquet' ORDER BY id")
    assert "title" not in [c[0] for c in rows.description]
    assert [r[9] for r in rows.fetchall()] == [None, 9007199254740991]


def test_only_the_exact_warehouse_name_counts():
    rows = [("PRXTRIAGE_WH", "Large"), ("PR_TRIAGE_WH", "X-Small")]
    assert pick_warehouse(["name", "size"], rows)["size"] == "X-Small"
    assert pick_warehouse(["name", "size"], rows[:1]) == {}
