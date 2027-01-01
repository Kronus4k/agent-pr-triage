# Can we read a PR as it was at opening?

Measured in the workflow [opening-state](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53067473264). Plan: [spec 3b](specs/3b-opening-state.md).

## Short answer

Yes for the title and the text. Mostly for the size. The dataset holds only the last version, but GitHub still has the first one.

Random sample of 200 PRs per agent. GitHub did not find 45 of the 1,200 PRs.

| Part | First version known | Not merged when known | Not merged when unknown |
| --- | --- | --- | --- |
| Title | 100% | 37.3% | |
| Text | 99.7% | 37.3% | 33.3% (3 PRs) |
| Changed lines | 92.1% | 38.3% | 25.3% |

The sample has the same number of PRs for each agent, so its share of unmerged PRs differs from the full data.

## What this means

- **Title and text:** safe to use when they come from the edit history. In all 404 edited PRs of the sample, the history stores the full text and not only the change.
- **Changed lines:** use with care. The first size is unknown after a force push or when all commits look newer than the PR. Those PRs are merged more often, so the missing value itself gives a hint about the ending. A test with and without this feature must show that the model does not use the hint.
- **Cost:** 120 API points for 1,200 PRs, with 10 PRs in each request.

## Example with made-up values

| Version | Title | Text |
| --- | --- | --- |
| In the dataset | Add login page | Adds the page, tests and docs. All checks pass. |
| At opening | [WIP] Add login page | I am starting on this task. |

A model that learns from the first row sees work that was done after opening.
