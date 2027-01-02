# The choice of the model for the replay test

Measured in the workflow [replay-model](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53227050543). The plan was [written first](specs/4b-replay-test.md). All PRs are from before January 2026. The check repositories are not in the learning data.

| Check period | PRs to learn from | PRs to check | Repositories | Not merged |
| --- | --- | --- | --- | --- |
| October 2025 | 41,430 | 1,550 | 52 | 36.4% |
| December 2025 | 70,648 | 2,647 | 71 | 33.4% |

Recall at 60% precision, with the best limit for each period:

| Model | October | December | Mean |
| --- | --- | --- | --- |
| Simple rule | 43.4% | 41.2% | 42.3% |
| A, without author facts | 34.0% | 68.9% | 51.5% |
| A | 37.8% | 70.1% | 54.0% |
| B, without author facts | 42.2% | 67.9% | 55.0% |
| **B** | 42.9% | 69.6% | 56.2% |
| C, without author facts | 41.8% | 64.5% | 53.2% |
| C | 42.4% | 65.7% | 54.0% |

**Chosen by the rules of the plan: B**, LightGBM with history and text facts. The flag limit is 0.4407.

With that limit:

| | October: precision | October: recall | December: precision | December: recall |
| --- | --- | --- | --- | --- |
| Simple rule | 60.0% | 43.4% | 62.6% | 38.8% |
| B | 60.0% | 42.9% | 69.0% | 55.5% |

## What to keep in mind

- In October no model beats the simple rule. The lead comes from December only.
- The limits move: for B the best limit was 0.4407 in October and 0.3565 in December. With the December limit, B had only 51.2% precision in October. So the precision of 60% is not safe on new PRs.
- These numbers are too good for the chosen model, because the same PRs were used to choose.
- The gap in the author history changes an author fact of 46.7% of the December PRs. It costs at most 0.3 points of recall at 60% precision, measured with one fixed setting.
