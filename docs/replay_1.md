# Replay test 1

Measured in the workflow [replay](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53234818438). The [plan](specs/4b-replay-test.md) and the [model](../models/replay_model.json.gz) were committed before any ending of these pull requests (PRs) was read.

## Short answer

- **The goal is not reached.** The flag "check this one first" is right in 54.9% of the cases. The goal is at least 60%.
- The model sorts the PRs clearly better than the simple rule. At 60% precision it finds 38.0% of the PRs that were not merged. The simple rule finds 17.6%.
- The flag marks 18.0% of the PRs and finds 45.4% of those that were not merged. Without a model, 21.8% of the marked PRs would be right.

"Not merged" means: without a merge 60 days after opening. This is a replay test on PRs from the past. It is not a live test.

## The test

15,302 PRs of AI agents, opened from September 4 to November 2, 2026 in 96 active repositories. The model learned from 181,740 PRs, opened until January 30, 2026. It never saw these repositories.

| | Flagged | Precision | Recall | Recall at 60% precision |
| --- | --- | --- | --- | --- |
| Flag every PR | 100.0% | 21.8% | 100.0% | 0.0% |
| Simple rule | 11.7% | 48.5% | 25.9% | 17.6% |
| Locked model | 18.0% | 54.9% | 45.4% | 38.0% |

Precision: share of the flags that are right. Recall: share of the unmerged PRs that get a flag. The last column uses the best limit for these PRs, so it is too good for real use.

95% ranges, from drawing the repositories again:

| | Precision | Recall | Recall at 60% precision |
| --- | --- | --- | --- |
| Simple rule | 36.4% to 65.1% | 13.8% to 40.0% | 4.7% to 36.4% |
| Locked model | 46.1% to 65.0% | 33.6% to 56.8% | 20.3% to 59.4% |

## The rule for success

| Part | Result | Passed |
| --- | --- | --- |
| 1. Precision of the flag is at least 60% | 54.9% | no |
| 2. The flag finds more unmerged PRs than the simple rule | +27.7 points, range +13.2 to +40.7 | yes |
| 3. Higher recall at 60% precision | +20.4 points, range +10.1 to +33.7 | yes |

Without part 1 the verdict is "not reached", also when the other parts pass. In part 2 the simple rule gets its best limit, because its own flag is below 60% precision.

## Where it is strong and weak

| Group | PRs | Not merged | Precision of the flag | Recall |
| --- | --- | --- | --- | --- |
| OpenAI_Codex | 2,700 | 34.1% | 72.6% | 52.5% |
| Cursor | 1,308 | 21.0% | 57.1% | 39.6% |
| Claude_Code | 11,018 | 18.7% | 48.2% | 44.1% |
| Devin | 245 | 27.3% | no flags | 0.0% |
| Copilot | 31 | 54.8% | 70.0% | 82.4% |
| Opened by a person | 14,515 | 21.8% | 60.3% | 45.3% |
| Opened by a bot account | 787 | 21.6% | 21.3% | 47.6% |
| Without the 10 largest repositories | 8,112 | 28.2% | 61.7% | 51.2% |

Agent names are the values of the dataset field `agent`. Nobody chose these groups as a goal before the test. A group above 60% is an idea for a new test and not a success. The groups have no ranges here. Copilot has only 31 PRs.

For PRs from bot accounts the flag is no better than chance.

## What may explain the lower precision

The limit was chosen on PRs of October and December 2025. There 33% to 36% of the PRs were not merged. In the replay it was 21.8%. With fewer unmerged PRs, the same limit can give more false flags. This test does not prove that this is the reason. The best limit also moved between October and December, when the shares were close to each other. See [the choice of the model](replay_choice.md).

## Limits

- The first run had a [technical error](reviews/4b-replay-correction.md): PRs of two months were twice in the history and two kinds of id were mixed. It was found after the first result was known. The model, the limit and the rule for success did not change. The first run gave 54.6% precision and 46.6% recall, so the verdict is the same.
- The 10 largest repositories have 47.0% of the PRs. That may be one reason for the wide ranges.
- The model learned from PRs that are 7 to 21 months older than the replay. AI agents change fast.
- The history of authors in other repositories ends on March 31, 2026.
- 396 PRs got their agent line after opening. With them the precision is also 54.9%. 30 PRs are left out, because their opening state is unknown.
- The repositories are active projects with several authors. The result says nothing about small projects.

## Next

Replay 2 uses the same model and the same limit on PRs from November 3 to December 5, 2026. It runs on February 4, 2027.
