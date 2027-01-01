# Spec 3b: model upgrade

Written before the texts were collected and before any of these models ran.

**Goal:** find out if the title and the text at opening, text embeddings or a tabular foundation model find more PRs that will not be merged.

## 1. Collect the opening state

**Input:** all PRs that the first model uses: opened before November 2, 2025 or from January 1 to January 30, 2026. **Output:** the first title, the first text and the draft state of each PR.

| Part | How it is known |
| --- | --- |
| Title | never renamed, or the old title in the first rename event |
| Text | never edited, or the stored version from the opening minute |
| Draft | the first draft event shows the state before it. Without an event, the state never changed |

- Source: the GitHub API, read only, inside the hourly limit of the workflow token (1,000 points).
- The opening time from GitHub must equal the time in the dataset. If not, the answer belongs to another PR and is not used.
- The texts stay in the workflow cache and not in a file for download, because they can hold names. The cache is not a secret store: other workflows of this repository can read it. The texts are public on GitHub. The log shows counts only.
- No events after the opening are stored, also not the fact that a title was changed.

## 2. Fair comparison

A live PR always has a title and a text. Old PRs without an answer are mostly deleted. So all models, also the earlier ones, learn and are tested on the same PRs: those with a known opening state. The report shows how many PRs are left out and how they ended.

Time split, metric and ranges stay as in [spec 3](3-first-model.md).

## 3. One change at a time

| Step | Model | Question |
| --- | --- | --- |
| A | LightGBM with the 28 history features | The starting point |
| B | A + text facts, for example length, draft, test plan | Do simple facts help? |
| C | B + embeddings of title and text | Does the meaning help more? |
| D | TabICLv2 with the features of B | Does a foundation model beat boosted trees? |

- All settings are chosen on October 2025.
- Embeddings come from a small open model that runs on a laptop. Their compression is learned only from the PRs to learn from.
- TabICLv2 has a BSD license, runs without a login and works on a CPU. TabPFN-3 has a [non-commercial license](https://docs.priorlabs.ai/models), so it is not used.
- The settings are committed first. Then one final test runs on January 2026.

**D uses fewer PRs.** TabICLv2 reads at most 10,000 examples here, because it must run on a free CPU. The report therefore also shows "B on the examples of D": LightGBM that learns from the same 10,000 PRs. It explains the result and is not a candidate.

The run stops when GitHub was asked for less than 99% of the PRs.

## 4. Decision rule

A step stays only when its main metric on the final test is higher than the step it builds on (B against A, C against B, D against B). The 95% range of the difference must also be above zero. The best model replaces the simple rule only when it passes the same check against the simple rule.

The first trial run of the collector printed one table that mixed 1,064 January PRs with older ones. It showed the share of unmerged drafts. The draft feature was planned before that run. The collector no longer prints endings from January.

January 2026 was already used once for the first model. This is its second and last use for version 1. Later claims need newer PRs.
