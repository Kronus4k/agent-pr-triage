# Spec 3b, check 1: can we read a PR as it was at opening?

**Goal:** measure for how many PRs GitHub still gives the first title, the first text and the first commits. Text and size features are only allowed for PRs where the first version is known.

**Input:** a random sample of 200 PRs per agent from the PRs with a known label. Read only, from the GitHub API.

**Output:** shares per agent and the API cost per PR. The log shows no title, text or name.

| Part | Counts as known when |
| --- | --- |
| Title | it was never changed, or the first rename event holds the old title |
| Text | it was never changed, or the edit history holds the version from the opening minute |
| Changed lines (estimate) | there was no force push, all commits could be read and one or more are dated before the opening |

**Warning:** a missing first version can hint at the ending. The report therefore shows the share of unmerged PRs for both groups.
