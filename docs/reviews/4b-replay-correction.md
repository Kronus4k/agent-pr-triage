# A technical error in the first run of Replay 1

**What happened.** The [first run](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53230757508) counted the PRs of February and March 2026 twice in the history of the 100 repositories. Both the dataset and the GitHub API have them. The code looked for equal ids, but the dataset uses another kind of id. The log showed it: no PR was found in both sources. About 6,200 PRs were double, in the history of the repository, the author and the agent. So the simple rule was affected too. The training was not affected, because it uses only the dataset.

| | id | Repository | Number |
| --- | --- | --- | --- |
| The same PR in the dataset | 101 | a/b | 7 |
| The same PR from the API | 909 | a/b | 7 |

(Made-up values.)

**Why the tests missed it.** The invented test data gave both copies the same id.

**What changes.** The two sources are compared by repository and number. The run stops when a PR is there twice. It also stops when opening times or authors differ in more than 5% of the PRs in both sources. The collected PRs are used again. The model, the limits, the metrics and the rule for success stay the same.

**What is reported.** Both runs. The first one missed the goal, with a precision of 54.6%. The error was found after the result was known, in the log of the comparison between the sources. The corrected run is the result that counts, also if it is worse.

The plan allows this: a technical error may be corrected once it is written down.

**Known limit:** 36 older PRs were open when the dataset ended and GitHub does not find them now. They look open in the history.

A second review with fresh context looked for more technical errors, so that one correction is enough. It found no other error of this size. Its points about the tests, the check of bot accounts and this text are corrected.
