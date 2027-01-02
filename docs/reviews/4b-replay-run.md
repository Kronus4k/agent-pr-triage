# Review: plan and measurement of the replay

A second review with fresh context read part 2 of [the plan](../specs/4b-replay-test.md) and its code before the start. It found no blocker and no look into the future.

| Finding | Result |
| --- | --- |
| The rule for success could say "reached" for a flag that finds almost nothing | The flag must also find more unmerged PRs than the simple rule in real use |
| Replay 2 had only one way to start | It can also be started by hand |
| The schedule would start again in 2028 | It stops in every year except 2027 |
| Changes on `main` could touch Replay 2 | Replay 2 uses the code at a fixed commit |
| After a collector error the old PRs would be used again | The cache has a version number |
| The report did not count PRs with an unknown opening state | It shows their number and how they ended |
| PRs of February and March that our search does not find could look open forever | Their ending is read too |
| The end dates were written twice | They come from one place. A test checks them |

A later review checked that Replay 2 can start at the fixed commit. It found one gap: the job `keep-cache` did not use the cache of Replay 2. It does now.

**Known and accepted:** the workflow cache holds public texts and scores by PR number. Pull requests are switched off, so no job from outside can read it.

**Open:** nothing.
