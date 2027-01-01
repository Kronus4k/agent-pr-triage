import duckdb
import pytest

from pr_triage.load_raw import SOURCE, TABLES, export, is_loaded, load, load_statements
from pr_triage.warehouse import guard_problems, pick

GOOD = {"size": "X-Small", "auto_suspend": 60, "resource_monitor": "PR_TRIAGE_RM"}
LIMIT = {"credit_quota": "50.00", "frequency": "MONTHLY", "level": "WAREHOUSE", "suspend_at": "100%", "suspend_immediately_at": None}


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
    assert guard_problems(GOOD, LIMIT) == []


@pytest.mark.parametrize("change", [
    {"size": "Large"}, {"auto_suspend": 600}, {"max_cluster_count": 2},
    {"resource_monitor": None}, {"resource_monitor": "null"}, {"resource_monitor": "OTHER_RM"},
    {"auto_suspend": None}, {"auto_suspend": 0}])
def test_an_unsafe_warehouse_stops_the_load(change):
    assert len(guard_problems(GOOD | change, LIMIT)) == 1


@pytest.mark.parametrize("change", [
    {"credit_quota": None}, {"credit_quota": "200.00"}, {"level": None}, {"level": "ACCOUNT"},
    {"suspend_at": None}, {"suspend_at": "150%"}, {"credit_quota": "null"}, {"suspend_at": "null"},
    {"frequency": "DAILY"}, {"frequency": None}])
def test_an_unsafe_credit_limit_stops_the_load(change):
    assert len(guard_problems(GOOD, LIMIT | change)) == 1


def test_a_hidden_credit_limit_stops_the_load():
    assert guard_problems(GOOD, {}) == ["no credit limit is visible"]


def test_a_missing_warehouse_stops_the_load():
    assert guard_problems({}, LIMIT)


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
    assert pick(["name", "size"], rows, "PR_TRIAGE_WH")["size"] == "X-Small"
    assert pick(["name", "size"], rows[:1], "PR_TRIAGE_WH") == {}


class OneTable:
    def __init__(self, row, columns):
        self.row, self.columns, self.statement = row, columns, ""

    def execute(self, statement):
        self.statement = statement
        return self

    def fetchall(self):
        if self.statement.startswith("DESCRIBE"):
            return [(column,) for column in self.columns]
        return [self.row] if self.row else []

    def fetchone(self):
        return self.row


COLUMNS = [column.upper() for column in TABLES["pull_request"]] + ["SOURCE_REVISION", "LOADED_AT"]


@pytest.mark.parametrize("row, columns, answer", [
    (None, COLUMNS, False), ((10, SOURCE, SOURCE), COLUMNS, True), ((9, SOURCE, SOURCE), COLUMNS, False),
    ((10, "old", SOURCE), COLUMNS, False), ((10, SOURCE, SOURCE), COLUMNS[1:], False)])
def test_a_complete_table_is_not_loaded_again(row, columns, answer):
    assert is_loaded(OneTable(row, columns), "pull_request", 10) is answer
