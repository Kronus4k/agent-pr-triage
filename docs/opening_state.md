# Can we read a PR as it was at opening?

Measured in the workflow [opening-state](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53068149072). Plan: [spec 3b](specs/3b-opening-state.md).

## Short answer

Yes for the title and the text. The size can only be estimated. The dataset holds the last version, but GitHub still has the first one for almost all PRs that exist today.

Random sample of 200 PRs per agent. GitHub did not find 45 of the 1,200 PRs. 31.1% of those 45 were not merged, against 37.3% of the PRs that were found.

| Part | Known, of the 1,155 PRs found | Known, of all 1,200 | Not merged when known | Not merged when unknown |
| --- | --- | --- | --- | --- |
| Title | 100% | 96.3% | 37.3% | |
| Text | 99.7% | 96.0% | 37.3% | 33.3% (3 PRs) |
| Changed lines, estimated | 92.1% | 88.7% | 38.3% | 25.3% |

The sample has about the same number of PRs for each agent, so its share of unmerged PRs differs from the full data.

## What this means

- **Title and text:** they can become features when they come from the edit history. 253 of the 1,155 titles were changed later. In all 404 PRs with an edited text, the newest stored version equals the current text. So the history stores full texts and not only the changes.
- **Changed lines:** use with care. The estimate adds up the commits that are dated before the opening. That date belongs to the commit and not to the push. 194 of the 1,064 estimates are zero lines.
- **Unknown size:** it is unknown after a force push, with more than 50 commits, after a partial answer or when all commits look newer than the PR. Overall those PRs are merged more often, but for Claude_Code and OpenAI_Codex it is the reverse. A missing value can therefore hint at the ending. A test with and without this feature must show that the model does not use the hint.
- **Cost:** 120 API points for 1,200 PRs, with 10 PRs in each request.

## Example with made-up values

| Version | Title | Text |
| --- | --- | --- |
| In the dataset | Add login page | Adds the page, tests and docs. All checks pass. |
| At opening | [WIP] Add login page | I am starting on this task. |

A model that learns from the first row sees work that was done after opening.
