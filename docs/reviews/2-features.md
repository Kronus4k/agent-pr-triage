# Review: features

A second review with fresh context counted all history features again in Python. It found no leak.

| Finding | Result |
| --- | --- |
| A named window may not exist in Snowflake | The window is written out each time |
| Errors in the author history passed all tests | A new test counts every history feature again, for all four groups |
| The slow recount ignored empty values | Fixed. Two more columns must have a value |
| The weekday could be negative for old dates | The base date is now Monday, January 1, 2018 |
| The spec said that the models run on Snowflake | Now "planned" |
| Only the last ending of a PR is stored | Written in the spec as a known limit |
| A sample option had no sample | Option removed |

One bug was found before the review: `greatest()` ignores empty values in DuckDB, so open PRs counted as ended at once. The test that changes the future caught it.
