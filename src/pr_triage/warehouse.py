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


def limit_problems(monitor: dict) -> list[str]:
    """Return what is wrong with the credit limit. The role sees it only with the MONITOR privilege."""
    if not monitor:
        return ["no credit limit is visible"]
    problems = []
    if not 0 < float(monitor.get("credit_quota") or 0) <= MAX_CREDITS:
        problems.append(f"the credit limit is not between 1 and {MAX_CREDITS}")
    if monitor.get("level") != "WAREHOUSE":
        problems.append("the credit limit is not set on a warehouse")
    actions = [str(monitor.get(k) or "").rstrip("%") for k in ("suspend_at", "suspend_immediately_at")]
    if not any(a and 0 < float(a) <= 100 for a in actions):
        problems.append("the credit limit does not stop the warehouse")
    return problems


def guard_problems(warehouse: dict, monitor: dict) -> list[str]:
    """Return the reasons not to use this warehouse. An empty list means it is safe."""
    problems = limit_problems(monitor)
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
    print("warehouse:", {k: warehouse.get(k) for k in ("name", "size", "auto_suspend", "auto_resume")})
    print("credit limit:", {k: monitor.get(k) for k in (
        "name", "credit_quota", "used_credits", "level", "suspend_at", "suspend_immediately_at")})
    problems = guard_problems(warehouse, monitor)
    if problems:
        raise SystemExit("Stop: " + ", ".join(problems))
