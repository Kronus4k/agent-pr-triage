"""Connect to Snowflake with the short-lived GitHub token and check the credit guard."""
import os

ROLE = "PR_TRIAGE_ROLE"
WAREHOUSE = "PR_TRIAGE_WH"
DATABASE = "PR_TRIAGE_DB"


def connect():
    import snowflake.connector

    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        authenticator="WORKLOAD_IDENTITY",
        workload_identity_provider="OIDC",
        token=os.environ["SNOWFLAKE_TOKEN"],
        role=ROLE, warehouse=WAREHOUSE, database=DATABASE,
        session_parameters={"TIMEZONE": "UTC", "QUERY_TAG": "pr-triage", "STATEMENT_TIMEOUT_IN_SECONDS": 1800},
    )


def guard_problems(warehouse: dict) -> list[str]:
    """Return the reasons not to use this warehouse. An empty list means it is safe."""
    problems = []
    if (warehouse.get("resource_monitor") or "null").lower() == "null":
        problems.append("no credit limit is visible")
    if warehouse.get("size") != "X-Small":
        problems.append(f"size is {warehouse.get('size')}, not X-Small")
    if not 0 < int(warehouse.get("auto_suspend") or 0) <= 60:
        problems.append("it does not suspend within 60 seconds")
    return problems


def pick_warehouse(names: list[str], rows: list[tuple]) -> dict:
    """SHOW ... LIKE treats an underscore as a wildcard, so keep only the exact name."""
    found = [dict(zip(names, row, strict=True)) for row in rows]
    return next((row for row in found if row["name"] == WAREHOUSE), {})


def read_warehouse(con) -> dict:
    cursor = con.cursor()
    cursor.execute(f"SHOW WAREHOUSES LIKE '{WAREHOUSE}'")
    return pick_warehouse([column[0].lower() for column in cursor.description], cursor.fetchall())


def check_guard(con) -> None:
    warehouse = read_warehouse(con)
    shown = {k: warehouse.get(k) for k in ("name", "size", "auto_suspend", "auto_resume", "resource_monitor")}
    print("warehouse:", shown)
    problems = guard_problems(warehouse)
    if problems:
        raise SystemExit("Stop: " + ", ".join(problems))
