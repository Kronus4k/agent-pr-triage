"""Connect to Snowflake with the short-lived GitHub token and check the credit guard."""
import os

ROLE = "PR_TRIAGE_ROLE"
WAREHOUSE = "PR_TRIAGE_WH"
DATABASE = "PR_TRIAGE_DB"
MONITOR = "PR_TRIAGE_RM"
MAX_CREDITS = 100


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


def number(value) -> float:
    """Snowflake shows numbers as text, for example 50.00 or 100%. Any other text counts as 0, so the check stops."""
    try:
        return float(str(value).rstrip("%"))
    except ValueError:
        return 0.0


def limit_problems(monitor: dict) -> list[str]:
    """Return what is wrong with the credit limit. The role sees it only with the MONITOR privilege."""
    if not monitor:
        return ["no credit limit is visible"]
    problems = []
    if not 0 < number(monitor.get("credit_quota")) <= MAX_CREDITS:
        problems.append(f"the credit limit is not above 0 and at most {MAX_CREDITS}")
    if str(monitor.get("frequency")).upper() not in ("MONTHLY", "YEARLY", "NEVER"):
        problems.append("the credit limit starts again more often than once a month")
    if monitor.get("level") != "WAREHOUSE":
        problems.append("the credit limit is not set on a warehouse")
    if not any(0 < number(monitor.get(k)) <= 100 for k in ("suspend_at", "suspend_immediately_at")):
        problems.append("the credit limit does not stop the warehouse")
    return problems


def guard_problems(warehouse: dict, monitor: dict) -> list[str]:
    """Return the reasons not to use this warehouse. An empty list means it is safe."""
    problems = limit_problems(monitor)
    # The level of the limit only says that it belongs to some warehouse. This field says which limit this one has.
    if warehouse.get("resource_monitor") != MONITOR:
        problems.append(f"the warehouse does not show {MONITOR} as its credit limit")
    if int(warehouse.get("max_cluster_count") or 1) > 1:
        problems.append("it can start more than one cluster")
    if warehouse.get("size") != "X-Small":
        problems.append(f"size is {warehouse.get('size')}, not X-Small")
    if not 0 < int(warehouse.get("auto_suspend") or 0) <= 60:
        problems.append("it does not suspend within 60 seconds")
    return problems


def pick(names: list[str], rows: list[tuple], wanted: str) -> dict:
    """SHOW ... LIKE treats an underscore as a wildcard, so keep only the exact name."""
    found = [dict(zip(names, row, strict=True)) for row in rows]
    return next((row for row in found if row["name"] == wanted), {})


def show(con, kind: str, name: str) -> dict:
    cursor = con.cursor()
    cursor.execute(f"SHOW {kind} LIKE '{name}'")
    return pick([column[0].lower() for column in cursor.description], cursor.fetchall(), name)


def check_guard(con) -> None:
    warehouse, monitor = show(con, "WAREHOUSES", WAREHOUSE), show(con, "RESOURCE MONITORS", MONITOR)
    print("warehouse:", {k: warehouse.get(k) for k in ("name", "size", "auto_suspend", "auto_resume", "resource_monitor")})
    print("credit limit:", {k: monitor.get(k) for k in (
        "name", "credit_quota", "used_credits", "frequency", "level", "suspend_at", "suspend_immediately_at")})
    problems = guard_problems(warehouse, monitor)
    if problems:
        raise SystemExit("Stop: " + ", ".join(problems))
