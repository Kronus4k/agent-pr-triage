# Model upgrade

Measured in the workflows [upgrade](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53099225238) (October 2025) and [upgrade-final](https://github.com/Kronus4k/agent-pr-triage/actions/runs/53111563549) (January 2026). The plan was [written first](specs/3b-model-upgrade.md).

## Short answer

- Text facts, embeddings and a foundation model do **not** clearly improve the main metric on newer PRs.
- On October 2025 the embeddings looked much better. On January 2026 this lead was gone on the main metric. C still found the most unmerged PRs in real use (8.4%), with a lower precision than A and B.
- No model clearly beats the simple rule at 80% precision. By the written rule, the simple rule stays.
- At 60% precision LightGBM finds about twice as many unmerged PRs as the simple rule. That level was not the goal of this test, so it has no range here.

## Data

GitHub still gave the first title, the first text and the draft state for 138,919 of 143,270 PRs (97.0%). All models learn and are tested on these PRs only.

| Period | PRs | Known opening | Not merged, known | Not merged, left out |
| --- | --- | --- | --- | --- |
| Learn, before November 2, 2025 | 100,426 | 98,015 | 30.7% | 35.5% |
| Test, January 2026 | 42,844 | 40,904 | 32.0% | 30.4% |

The numbers differ a little from the first model, because the PRs without a known opening are left out.

## Final test

40,904 PRs in 5,857 repositories.

| Model | Recall at 80% precision (main metric) | 95% range | Precision in real use | Recall in real use | Average precision |
| --- | --- | --- | --- | --- | --- |
| Simple rule | 6.9% | 2.3% to 12.6% | 80.3% | 6.3% | 55.6% |
| A: LightGBM, history | 9.1% | 4.4% to 14.5% | 86.4% | 5.4% | 60.8% |
| B: A with text facts | 9.5% | 4.9% to 14.3% | 86.4% | 5.7% | 61.4% |
| C: B with embeddings | 8.7% | 5.2% to 13.6% | 80.6% | 8.4% | 61.6% |
| D: TabICLv2 | 7.7% | 0.8% to 13.7% | 87.5% | 2.3% | 60.5% |
| B on the 10,000 examples of D | 5.9% | 1.4% to 11.8% | 82.1% | 3.9% | 60.0% |

The main metric reads its limit from the test data. Real use has a limit that was fixed on October 2025.

## Decision

| Model | Against | Difference in points | 95% range | Result |
| --- | --- | --- | --- | --- |
| B | A | +0.4 | -2.4 to +2.4 | not clearly better |
| C | B | -0.8 | -2.2 to +1.1 | not clearly better |
| D | B | -1.8 | -7.1 to +1.8 | not clearly better |
| A | Simple rule | +2.2 | -0.9 to +5.6 | not clearly better |
| B | Simple rule | +2.6 | -1.4 to +5.7 | not clearly better |
| C | Simple rule | +1.8 | -1.9 to +4.9 | not clearly better |
| D | Simple rule | +0.8 | -4.1 to +4.6 | not clearly better |

The ranges come from drawing the test repositories again. They do not cover a new training run.

## The October lead of the embeddings did not hold

| Recall at 80% precision | October 2025, used to choose | January 2026, final test |
| --- | --- | --- |
| Simple rule | 4.0% | 6.9% |
| A | 2.1% | 9.1% |
| B | 4.5% | 9.5% |
| C | 9.9% | 8.7% |
| D | 0.9% | 7.7% |

October picked the settings, so its numbers can be too good. Still, all models except C scored higher in January. The January models learned from more PRs, so the two months cannot be compared directly. The wide ranges show that the metric is unstable. It depends on a small group of PRs with the highest scores.

## Other precision levels

Recall on the test, with the best limit for each level:

| Model | 50% precision | 60% | 70% | 80% | 90% |
| --- | --- | --- | --- | --- | --- |
| Simple rule | 65.7% | 28.5% | 16.2% | 6.9% | 3.2% |
| A | 77.7% | 53.4% | 22.5% | 9.1% | 1.1% |
| B | 79.1% | 54.1% | 24.7% | 9.5% | 1.7% |
| C | 78.5% | 55.6% | 27.3% | 8.7% | 2.6% |
| D | 78.6% | 50.7% | 24.1% | 7.7% | 0.6% |

## Where it is weak

One third of the test PRs come from Copilot. At 80% precision every model finds at most 3.3% of the unmerged ones. For Claude_Code PRs the models A to D find 21.6% to 24.5%, with the best limit for that group.

## Limits

- January 2026 is now used twice. A new claim needs newer PRs.
- TabICLv2 had only 10,000 examples, because it ran on a free CPU. With the same examples it scores 1.8 points above LightGBM, range -3.4 to +5.0. So that is not certain.
- Claude_Code PRs are mostly found by a line in their final text. That line can be added or removed after opening.
- 1.2% of the PR numbers now lead to a PR with another opening time. They are left out.
