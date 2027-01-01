# Spec 4a: which repositories to follow live

**Status: approved on January 1, 2027.** The list is used first for a replay test on PRs from September to December 2026.

**Goal:** a fixed list of about 100 public repositories. New PRs from AI agents in these repositories get a score each day.

**Input:** AIDev v5, PRs opened until March 31, 2026. **Output:** `models/live_repositories.csv`.

| Rule | Reason |
| --- | --- |
| At least 20 agent PRs in February and March 2026 | Enough new PRs to measure the score |
| At most 600 agent PRs in these two months | One repository must not decide the result |
| The first agent PR is older than 90 days | The history features need a past |
| The owner has not opened agent PRs in the list himself | Personal repositories would show the work of one person |
| At least 3 different people or bots opened agent PRs | The same reason |
| At most 2 repositories for each owner | More variety |
| From the repositories that pass: 100 by chance, with a fixed seed | No choice by result. The share of merged PRs is not used |

**Result:** 538 repositories pass the rules. The 100 in the list had 6,259 agent PRs in February and March 2026, about 106 per day.

**Limits:** the data ends in March 2026. Some repositories can be inactive, renamed or archived today. The first live run must check that.

The live job only reads. It never writes to these repositories.
