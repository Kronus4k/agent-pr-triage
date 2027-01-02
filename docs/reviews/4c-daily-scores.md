# Review: daily scores

A second review with fresh context read [the plan](../specs/4c-daily-scores.md) and its code before the first run. It found no look into the future and no effect on Replay 2. The daily code gives the same scores as the replay for all 15,698 pull requests of Replay 1 ([run](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53248727115)).

| Finding | Result |
| --- | --- |
| A failed save of the cache gives only a warning. The next day the lost pull requests would get a new score and a new time | The job checks that the file was saved. Snowflake gets exactly that file |
| The check before Snowflake compared only the number of rows. An old file with new scores could replace the first scores | The job stops when one score in Snowflake is missing or different in the file. A test covers it |
| A change on `main` in January could change later scores | The job uses the code of one fixed commit |
| Two failed first days would block the job | A person can start it by hand and say that there are no earlier scores |
| The plan said too much about what the score can know | Corrected |
| A start by hand after the period would add late scores | The job stops |
| The export of Replay 2 would push out the export of Replay 1 | Each one has its own name in the cache |

**Known and accepted:** the scheduled job for Replay 2 writes the tables to Snowflake twice. That is the second chance when the first start fails.

**Proven after the merge.** The trial on pull requests of January 1 and 2 ran twice. The [first run](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53249296877) saved 205 scores. The [second run](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53250943162) found all 205 in Snowflake with exactly the same values and scored nothing again. The trial counts for no result.

**Open:** nothing.
