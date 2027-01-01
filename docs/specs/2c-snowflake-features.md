# Spec 2c: features on Snowflake

**Goal:** the same dbt models run on Snowflake and on DuckDB. Every value is the same.

**Inputs:** the raw tables in `PR_TRIAGE_DB.RAW` and the opening texts from the workflow cache. **Outputs:** the schemas `STAGING`, `INTERMEDIATE` and `FEATURES` in `PR_TRIAGE_DB`.

1. Check the credit limit. Stop when it cannot be read.
2. Save the opening texts as `RAW.OPENING_TEXT`. They were only in a cache that GitHub can delete. They can hold names, so they are not published and the log shows counts only.
3. Run all dbt models and tests on Snowflake.
4. Compare all columns of `pr_features` and `pr_text_features` with DuckDB, PR by PR. Numbers may differ by one millionth, because averages can differ in the last digits.
5. The job fails when one value differs.

The job runs only from `main`, with a login token that lives for a few minutes.
