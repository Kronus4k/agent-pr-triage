# Spec 4b: replay test

**Status: part 1 is fixed before the texts of November and December 2025 were read. Part 2 follows when the model is locked.**

**Goal:** find out if the flag "check this one first" works on pull requests (PRs) that no choice has seen. The goal is a precision of at least 60% with more unmerged PRs found than the simple rule finds.

This is a replay test. The PRs are from the past, but the model and the plan are locked before any code reads how they ended.

## Part 1: choose the model

Only PRs opened before January 2026 are used to choose. January 2026 is used up as a test. It can only be training data for the final model.

**Two check periods**

| Check on PRs opened in | Learn from PRs opened |
| --- | --- |
| October 2025 | before August 2, 2025 |
| December 2025 | before October 2, 2025 |

The gap of 60 days keeps unfinished labels out. October was used to choose before. December was never used.

**The PRs must look like the replay**

- The 100 repositories of the replay are left out everywhere: from learning and from checking. So the replay also tests unseen repositories.
- The check uses only repositories that pass the rules of [spec 4a](4a-live-repositories.md) at that time: in the two full months before the check month they had 20 to 600 agent PRs, at least 3 authors opened agent PRs, the owner opened none and the first agent PR is at least 90 days older than the check month.
- After March 31, 2026 the history of an author in other repositories is not known. In the replay that gap is 5 to 7 months. The check copies it: endings and openings of an author in other repositories are removed when they are less than 5 months older than the start of the check month.

**Candidates**

| Name | Facts |
| --- | --- |
| Simple rule | Share of earlier agent PRs in this repository that were not merged |
| A | History |
| B | A + text facts |
| C | B + embeddings of the title and the text |

A, B and C are LightGBM models. Each one also gets a version without the 5 facts about an author in all repositories, because the replay knows them only in part. TabICLv2 is not used again: it was not better and it is slow.

**How to choose**

1. Settings of each candidate: highest mean average precision over the two check periods.
2. Model: highest mean recall at 60% precision over the two check periods. A simpler model wins when it is at most 1 point lower. Simple means fewer facts: A without author facts, A, B without author facts, B, C without author facts, C.
3. Flag limit: for each check period, the lowest score that still gives 60% precision. The higher of the two limits is used. This is a small safety margin.
4. The simple rule gets its limit in the same way.

## Part 2: the locked plan

Follows after part 1 and before any ending of a replay PR is read.
