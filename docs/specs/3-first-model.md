# Spec 3: first model

Written before the first training run.

**Goal:** find out if a model beats a simple rule at spotting PRs that will not be merged within 60 days.

**Input:** `pr_features`. **Output:** a comparison report from the workflow `train`.

## Time split

The label needs 60 days. On January 1, 2026, only PRs opened until November 1, 2025 have a full label. The split follows that fact.

| Step | Learn from PRs opened | Check on PRs opened |
| --- | --- | --- |
| 1. Choose settings and the warning limit | before August 2, 2025 | October 1 to November 1, 2025 |
| 2. Final test, used once | before November 2, 2025 | January 1 to January 30, 2026 |

- Step 1 picks the settings by average precision, then the warning limit.
- The chosen settings are committed in `models/first_model.json`. Only that commit starts step 2, so the test period is not used while the code still changes.
- Step 2 trains again on more PRs with the same settings and limit. The limit belongs to the earlier model and has no safety margin, so the precision on the test can fall below 80%.
- The gap of 60 days keeps unfinished labels out of the training data.

## Models

| Model | Description |
| --- | --- |
| Warn always | The lower limit for precision |
| Simple rule | Share of earlier agent PRs in this repository that were not merged. Repositories with few PRs move towards the average |
| Logistic regression | All features |
| LightGBM | All features |

## Metric

Recall is the share of unmerged PRs that get a warning. Precision is the share of warnings that are right.

- **Main metric:** recall at 80% precision, with the limit read from the test data. It compares how well each model sorts the PRs. It is too good for real use.
- **Real use:** precision and recall with the limit from step 1. The report always shows both next to the main metric.
- A 95% range comes from drawing the test repositories again 500 times, because PRs of one repository are alike. It does not cover a new training run.

## Decision rule

LightGBM stays only if it has a higher main metric than both simpler models. The 95% range of each difference must also be above zero. If not, the simpler model stays.

## Groups in the report

1. Repositories that are not in the training data.
2. Repositories without any earlier agent PR.
3. The test without its 10 largest repositories.
4. Each agent.
