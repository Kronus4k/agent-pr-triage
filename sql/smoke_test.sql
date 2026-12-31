-- Before: two raw rows. After: one feature row per pull request.
CREATE SCHEMA IF NOT EXISTS PR_TRIAGE_DB.SMOKE_TEST;
USE SCHEMA PR_TRIAGE_DB.SMOKE_TEST;

CREATE OR REPLACE TEMPORARY TABLE RAW_PR AS
SELECT PARSE_JSON(column1) AS payload
FROM VALUES
  ('{"number": 1, "files": ["src/a.py", "tests/test_a.py"]}'),
  ('{"number": 2, "files": ["src/b.py"]}');

SELECT
  payload:number::INT AS pr_number,
  ARRAY_SIZE(payload:files) AS files_changed,
  COUNT_IF(f.value::STRING LIKE 'tests/%') > 0 AS has_tests
FROM RAW_PR, LATERAL FLATTEN(input => payload:files) f
GROUP BY ALL
ORDER BY pr_number;

SELECT CURRENT_USER() AS login, CURRENT_ROLE() AS role, CURRENT_WAREHOUSE() AS warehouse;
