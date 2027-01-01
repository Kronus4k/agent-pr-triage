# Review: more opening texts and the choice for the replay test

A second review with fresh context read the code and part 1 of [the plan](../specs/4b-replay-test.md).

| Finding | Result |
| --- | --- |
| Repositories of a check period were also in the learning data, but the replay repositories are unseen | They are now left out of learning for that period |
| The copied gap in the author history leaves October almost empty | Only December copies the gap. It alone decides about the author facts |
| "At most 1 point lower" had no fixed reference | It now refers to the highest value |
| A limit of infinity was possible without a rule | Such a candidate is not eligible |
| The time limits of the steps were longer than the job | The last step stops after 110 minutes. A new run continues |
| The log would print endings of November and December 2025 | The report hides them |
| GitHub stops a schedule after 60 days without a commit | Noted in the workflow |

**Open:** nothing.
