# Review: features on Snowflake

A second review with fresh context read the branch before its first run on Snowflake.

| Finding | Result |
| --- | --- |
| The login action keeps an old token, so later steps could log in with an expired one | The token is emptied before each new login |
| Snowflake rounds `seconds / 3600.0` to 6 digits and DuckDB does not | The division uses a double on both platforms |
| The comparison was too generous with large numbers | Whole numbers must be equal. Averages have a fixed tolerance |
| A query of dbt that hangs could use credits for hours | dbt stops a query after 30 minutes |
| A new collection that is not complete could replace the saved texts | Fewer texts never replace the copy |
| A table with new columns would not load again | The check compares the columns too |
| The role may not see which limit the warehouse has | The job then stops before it uses credits. The first run shows it |

**Open:** nothing.

**First run:** the 33 columns of `pr_features` were equal. Then the comparison stopped with an error, because one DuckDB connection was used for too much. The first correction did not work. A second review found that. A test now runs the whole comparison with a second DuckDB file in the place of Snowflake.
