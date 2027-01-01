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

Step 2 trains again with the settings and the warning limit from step 1. The gap of 60 days keeps unfinished labels out of the training data.

## Models

| Model | Description |
| --- | --- |
| Warn always | The lower limit for precision |
| Simple rule | Share of earlier agent PRs in this repository that were not merged. Repositories with few PRs move towards the average |
| Logistic regression | All features |
| LightGBM | All features |

## Metric

- **Main metric:** highest recall with a precision of at least 80%. Recall is the share of unmerged PRs that get a warning. Precision is the share of warnings that are right.
- The warning limit comes from step 1. The test shows the real precision, also when it falls below 80%.
- The report also shows the recall at 80% precision when the limit is chosen on the test data. That number is too good for real use, but it compares the models fairly.
- A 95% range comes from drawing repositories again 500 times, because PRs of one repository are alike.

## Decision rule

LightGBM stays only if its main metric on the test is higher than that of the simpler models. The 95% range of the difference must also be above zero.

## Groups in the report

1. Repositories that are not in the training data.
2. Repositories without any earlier agent PR.
3. Each agent.
