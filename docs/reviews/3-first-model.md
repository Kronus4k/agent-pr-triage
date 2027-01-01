# Review: first model

A second review with fresh context read the code and ran it on invented data before the first run on real data.

| Finding | Result |
| --- | --- |
| Every push would have used the test period | Step 1 and the final test are separate. Only a commit of the settings starts the test |
| The decision rule and the code used different metrics | The spec names the metric. The report prints the difference, its range and the verdict |
| A tiny change of the average could remove all warnings of the simple rule | The warning limit is halfway to the next lower score. A test checks it |
| Empty cases gave wrong ranges | They are left out. Tests added |
| The ranges do not cover a new training run | Written in the spec |

After the review, a table with other precision levels was added. It was added before the final test ran.
