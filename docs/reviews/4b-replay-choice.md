# Review: choice and lock of the replay model

A second review with fresh context compared the code with part 1 of [the plan](../specs/4b-replay-test.md). It found no difference from the plan and no look into the future.

| Finding | Result |
| --- | --- |
| The embeddings part was saved with 7 digits. A few scores changed after loading | Saved with 9 digits. The lock stops when one score changes |
| The check for a complete collection looked at all months together | It now looks at each month |
| The plan did not say when a candidate below 60% is removed | It is removed before the author facts are compared |

**Open:** nothing.
