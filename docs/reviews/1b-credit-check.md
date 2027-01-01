# Review: the credit check

A second review with fresh context read commit 9181f79, which made the load read the credit limit itself.

| Finding | Result |
| --- | --- |
| The check did not prove that the limit belongs to this warehouse. A limit on another warehouse would pass | The warehouse must name the limit `PR_TRIAGE_RM` as its own. Tests check it |
| A limit that starts again each day would pass, but never stop anything | Only a limit per month, per year or without a new start passes |
| Unexpected text in a number stopped the job with an unclear error | Such text now counts as 0 and the job stops with a clear reason |
| A warehouse with more than one cluster would pass | It stops now |
| One spelling of the account name was not hidden in the log | Hidden now |

The reviewer found no false pass in the other parts: a hidden limit, a limit above 100 and a limit that only sends a message all stop the load.
