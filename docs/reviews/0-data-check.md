# Review: data check

A second review with fresh context compared every number with the workflow logs. It found no blocker.

| Finding | Result |
| --- | --- |
| The agent field is derived, so "safe" was too generous | Confirmed in the dataset card. Claude_Code is now "small risk" and listed in the limits |
| The 80% figure was shown without the 52.6% of the smaller table | Both are shown |
| Some numbers came from older runs | The report code now measures them. Older runs are linked |
| "Old PRs were read again" claimed too much | Now "at least some" |
| The edit check counted every failure as a missing PR | Errors are counted by type. All 73 were "not found" |
| An error message could print a repository owner | Only the error type is printed |
| A new label setting did not start the workflow | Paths added |
| The one-minute rule had no test | Three tests added |
