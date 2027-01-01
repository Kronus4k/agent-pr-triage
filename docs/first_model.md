# First model

Measured in the workflow [final-test](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53065561433). The plan was [written first](specs/3-first-model.md).

## Short answer

- A warning from the simple rule was right in **83.4%** of cases (95% range 75.2% to 89.0%), but it found only **4.7%** of the unmerged PRs.
- LightGBM has the highest main metric and the highest average precision. Its lead over the simple rule on the main metric is **not certain**, so the simple rule stays for now.
- With facts from before the PR alone, 80% precision is reached only for a small part of the PRs.

## Test

The models learned from 100,426 PRs opened before November 2, 2025. The test used 42,844 PRs from January 2026 in 6,015 repositories. 31.9% of them were not merged within 60 days.

| Model | Recall at 80% precision (main metric) | 95% range | Precision in real use | Recall in real use | Average precision |
| --- | --- | --- | --- | --- | --- |
| Warn always | 0.0% | | 31.9% | 100.0% | 31.9% |
| Simple rule | 7.0% | 2.2% to 12.3% | 83.4% | 4.7% | 55.4% |
| Logistic regression | 0.0% | 0.0% to 3.3% | 75.1% | 2.2% | 57.5% |
| LightGBM | 10.0% | 5.1% to 14.7% | 86.3% | 5.7% | 60.8% |

- **Recall:** the share of unmerged PRs that get a warning.
- **Precision:** the share of warnings that are right.
- **Main metric:** the limit is read from the test data, so it compares the models but is too good for real use.
- **95% range:** it comes from drawing the test repositories again. It does not cover a new training run.
- **Real use:** the limit was fixed on PRs from October 2025, before the test.

## Decision

| LightGBM against | Difference in the main metric | 95% range | Result |
| --- | --- | --- | --- |
| Simple rule | +2.9 points | -0.7 to +6.4 | not clearly better |
| Logistic regression | +9.9 points | +4.3 to +13.9 | better |

The differences come from unrounded numbers. The plan asks for a range above zero against both. LightGBM does not pass.

## A lower precision finds many more PRs

Recall on the test, with the best limit for each level:

| Model | 50% precision | 60% | 70% | 80% | 90% |
| --- | --- | --- | --- | --- | --- |
| Simple rule | 64.8% | 28.4% | 16.4% | 7.0% | 3.2% |
| Logistic regression | 73.7% | 44.1% | 14.7% | 0.0% | 0.0% |
| LightGBM | 76.8% | 53.4% | 22.8% | 10.0% | 1.5% |

## Where it is weak

LightGBM in real use:

| Group | PRs | Precision | Recall |
| --- | --- | --- | --- |
| Repositories in the training data | 25,711 | 86.8% | 7.6% |
| Repositories not in the training data | 17,133 | 84.6% | 2.9% |
| Repositories without an earlier agent PR | 2,579 | 100.0%, from only 2 or 3 warnings | 0.2% |
| Without the 10 largest repositories | 37,403 | 86.4% | 6.6% |
| Claude_Code | 23,602 | 91.0% | 8.0% |
| Copilot | 14,129 | 78.7% | 4.1% |
| Cursor | 1,454 | 63.6% | 3.9% |
| Devin | 1,156 | 96.6% | 7.7% |
| Google_Jules | 832 | no warnings | 0.0% |
| OpenAI_Codex | 1,671 | 80.0%, from about 5 warnings | 0.8% |

A repository without an earlier agent PR gets almost no warnings. The model still sorts these PRs (average precision 62.6%), but with half of them not merged, few scores pass the fixed limit.

## What the model uses

The two strongest features make up 55.7% of the gain in LightGBM: the merged share of this agent in the repository (34.8%) and the merged share of this author in the repository (20.9%).

## Next

The model does not know what the PR contains. Title, text and size at opening are missing, because the dataset stores only later values. GitHub keeps the first title and text, so the next step is to read them.
