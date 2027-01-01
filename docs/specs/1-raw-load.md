# Spec 1: raw load to Snowflake

**Goal:** the AIDev tables that version 1 needs are in `PR_TRIAGE_DB.RAW`, with a check that no row is lost.

**Inputs:** AIDev v5 files, pinned to one commit. See `src/pr_triage/settings.py`.

**Outputs**

| Table | One row per | Columns left out |
| --- | --- | --- |
| `PULL_REQUEST` | PR in a repository with more than 100 stars | title, body, html_url |
| `ALL_PULL_REQUEST` | PR in any repository | title, body, html_url |
| `REPOSITORY` | Repository with more than 100 stars | none |
| `ALL_USER` | PR author | followers, following |

Title and body change after opening, so version 1 cannot use them. See [the data check](../data_check.md).

**Rules**

1. Raw means raw: dates stay text. dbt changes the types later.
2. The load stops when it cannot read the credit limit `PR_TRIAGE_RM`, when that limit is above 100 credits, when it starts again more often than once a month or when it does not stop the warehouse. It also stops when the warehouse does not show this limit as its own, is larger than X-Small, has more than one cluster or does not suspend within 60 seconds. The role needs the `MONITOR` privilege on the credit limit.
3. Each table loads into a new table first. It replaces the live table only when the row count equals the file.
4. A second run gives the same result. A table that has all rows of the same dataset version already is not loaded again.
5. The job runs only from `main`, with a short-lived login token.
6. The log shows no account identifier.
