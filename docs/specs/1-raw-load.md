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
2. The load stops when the warehouse shows no credit limit, is larger than X-Small or does not suspend within 60 seconds. The check cannot see what the limit does when it is reached.
3. Each table loads into a new table first. It replaces the live table only when the row count equals the file.
4. A second run gives the same result.
5. The job runs only from `main`, with a short-lived login token.
6. The log shows no account identifier.
