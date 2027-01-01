# Spec 4b: replay test

**Status: part 1 is fixed before the texts of November and December 2025 were read. Part 2 follows when the model is locked.**

**Goal:** find out if the flag "check this one first" works on pull requests (PRs) that no choice has seen. The goal is a precision of at least 60% with more unmerged PRs found than the simple rule finds.

This is a replay test. The PRs are from the past, but the model and the plan are locked before any code reads how they ended.

## Part 1: choose the model

Only PRs opened before January 2026 are used to choose. January 2026 is used up as a test. It can only be training data for the final model.

**Two check periods**

| Check on PRs opened | Learn from PRs opened |
| --- | --- |
| October 1 to November 1, 2025 | before August 2, 2025 |
| December 1 to December 31, 2025 | before October 2, 2025 |

The gap of 60 days keeps unfinished labels out. October was used to choose before. No model was checked on December before.

**The check must look like the replay**

- The 100 repositories of the replay are left out everywhere: from learning and from checking.
- The repositories of a check period are left out of learning for that period. So every check is a test on unseen repositories, as the replay is.
- The check uses only repositories that pass the main rules of [spec 4a](4a-live-repositories.md) at that time. In the 61 days before the check they had 20 to 600 agent PRs. At least 3 authors opened agent PRs and the owner opened none. The first agent PR is at least 90 days older than the check.
- Two rules of spec 4a are not copied: the limit of 2 repositories for each owner and the choice by chance.
- Only PRs with a known opening state count, for all models, as in [spec 3b](3b-model-upgrade.md).

**The gap in the author history**

After March 31, 2026 the history of an author in other repositories is not known. In the replay that gap is 5 to 7 months. The December check copies it: for the PRs to check, everything that an author did in other repositories on or after July 1, 2025 is removed. The PRs to learn from keep the full history, as in the replay. October cannot copy the gap, because almost no history is older than May 2025. So October uses the full history.

**Candidates**

| Name | Facts |
| --- | --- |
| A | History |
| B | A + text facts |
| C | B + embeddings of the title and the text |

These are LightGBM models. Each one also gets a version without the 5 facts about an author in all repositories. The simple rule (share of earlier agent PRs in this repository that were not merged) is the baseline and not a candidate. TabICLv2 is not used again: it was not better and it is slow.

**How to choose**

1. Settings of each candidate: the highest mean average precision over the two check periods. With equal values the first one in the list wins.
2. With or without author facts: decided for A, B and C on December only, by recall at 60% precision. Without author facts wins when it is at most 1 point lower.
3. Model: take the highest mean recall at 60% precision of the three. The simplest model within 1 point of that value wins. The order is A, B, C.
4. Flag limit: for each check period, the limit with the highest recall at a precision of at least 60%. The higher of the two limits is used. This is a small safety margin.
5. A candidate, also a version without author facts, that does not reach 60% precision in both periods is not eligible. It is removed before step 2. If none is eligible, there is no model to lock and Umar decides.
6. The simple rule gets its limit in the same way. If it never reaches 60%, it never flags.

The report also shows the recall and the precision of each candidate at the shared limit, the number of PRs and repositories in each check and the share of the largest repository.

## Part 2: the locked plan

Follows after part 1 and before any ending of a replay PR is read.
