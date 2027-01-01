# Data check

Measured with `pr_triage.data_check` and `pr_triage.edit_check` in the workflow [data-check](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53061439287). The row counts of the older release come from a [separate run](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53055595404).

## Short answer

- Use **AIDev v5** (cutoff March 31, 2026). It is the newest release. AIDev-7.6M has the same file sizes and row counts.
- Learn from the PRs in repositories with more than 100 stars: **193,657 PRs** stay with the 60-day window. **31.4%** of them are not merged.
- Enough facts are known at opening to continue: the agent, the time, the repository and the history before the PR.
- The title, the text, the changed files and the PR size are **not safe** in this dataset. Version 1 does not use them.

## Which release

| Release | PRs in the large table | PRs in the smaller table | Cutoff |
| --- | --- | --- | --- |
| AIDev-2.7M (v4) | 2,743,854 | 71,677 | November 2025 |
| AIDev (v5), also AIDev-7.6M | 7,685,281 | 361,296 | March 31, 2026 |

The smaller table of v5 holds repositories with more than 100 stars. The large table has 20.3% unmerged PRs, but its PRs merge much faster: 80.3% of its merged OpenAI_Codex PRs merge within 5 minutes, against 52.6% in the smaller table. Such a fast merge leaves no time for a reviewer to use a score, so the smaller table fits this project better. The large table is still useful to count the history of a repository and an author.

## The label window

A PR stays only when the full window fits before the cutoff. Merged PRs follow the same rule. If only the finished PRs stayed, recent months would look better than they are.

| Days | PRs that stay | Not merged | Merges after the limit |
| --- | --- | --- | --- |
| 14 | 315,748 | 33.6% | 6,845 |
| 30 | 264,339 | 32.1% | 2,752 |
| **60** | **193,657** | **31.4%** | **1,041** |

With 60 days, 1,041 PRs merge after the limit and get the label "not merged". That is 0.5% of the PRs that stay. A shorter window keeps more PRs, but gives more of them a wrong label.

At least some old PRs were read again near the cutoff: each opening month since March 2025 has an ending dated April 2026.

## What is known when a PR opens

| Field | Verdict | Reason |
| --- | --- | --- |
| Opening time, PR number | Safe | Set at opening and never changed |
| Agent: Copilot, Cursor, Devin, Google_Jules, OpenAI_Codex | Safe | The dataset authors find them by branch name or bot account |
| Agent: Claude_Code | Small risk | Mostly found by a line in the final PR text. That line can be added or removed after opening |
| Author opens a PR in their own repository | Small risk | Follows from the author and the repository name. Both names come from the collection date |
| Author account date | Safe | The date does not change |
| Earlier PRs of the repository, the author and the agent | Safe with care | Count an opening or an ending only when it happened before this PR opened |
| Main language, fork | Small risk | Read at the collection date. They rarely change |
| Stars, forks, followers | **Leak** | Values from the collection date |
| Title | **Leak** | Changed later in 91% of the Copilot PRs. Copilot PRs with an unchanged title are not merged in 83% of cases, against 38% for the others |
| Text (body) | **Leak** | Changed later in 96% of the Copilot PRs and 26% of the Claude_Code PRs |
| Commits, changed files, PR size | **Leak** | The dataset has 1,722,098 commit events and none has a date. Later commits cannot be separated from the first ones |
| Linked issues | **Leak** | Read from the final text or from later events |
| Comments, reviews, labels, closing | **Leak** | They happen after opening |

Agent names are the values in the dataset field `agent`.

### How often the text changes

Random sample of 400 PRs per agent, read from the GitHub API. GitHub did not find 73 of the 2,400 PRs.

| Agent | PRs found | Text changed | Title changed |
| --- | --- | --- | --- |
| Claude_Code | 384 | 25.8% | 7.3% |
| Copilot | 394 | 95.9% | 91.4% |
| Cursor | 393 | 24.2% | 14.5% |
| Devin | 360 | 34.7% | 8.6% |
| Google_Jules | 397 | 11.1% | 2.5% |
| OpenAI_Codex | 399 | 7.0% | 2.3% |

A change counts when it comes more than one minute after opening.

## Limits of this data

- The dataset holds only PRs that its authors could link to an AI agent. A Claude_Code PR without the usual text line is missing.
- Repositories were chosen by their stars at the collection date, not at the PR date.
- Deleted repositories and PRs are missing.
- The mix of agents changes fast. In June 2025 most PRs came from OpenAI_Codex. In January 2026 most came from Claude_Code.

## Next idea

GitHub keeps the edit history of a PR. The API can return the first title and text. That would make text features safe, but it needs one extra read for each PR.
