# Spec 2: features

**Goal:** one row per PR with facts that were known when the PR opened, plus the label.

**Inputs:** the raw AIDev tables. **Output:** the dbt model `pr_features`.

| Group | Example | Counts |
| --- | --- | --- |
| PR | agent, opening hour, PR number | the PR itself |
| Repository | share of earlier agent PRs that were merged | all agent PRs in the repository |
| Author | PRs opened in the last 30 days | all agent PRs of the author, in all repositories. Empty for bots |
| Author in the repository | earlier PRs here | both |
| Agent in the repository | share merged | both |

Each feature has the field `known_at_opening` in [pr_features.yml](../../dbt/models/features/pr_features.yml). Training reads its feature list from that file.

**How the history works**

1. Each earlier PR gives dated events: it opens, then it ends.
2. Each PR asks one question at its opening second.
3. A running sum answers all questions in one pass.
4. At the same second the question comes first. A PR never counts itself.

| Time | Event in one repository | Earlier PRs | Earlier merges |
| --- | --- | --- | --- |
| 09:00 | PR 1 opens | 0 | 0 |
| 10:00 | PR 2 opens | 1 | 0 |
| 11:00 | PR 1 is merged | | |
| 12:00 | PR 3 opens | 2 | 1 |

**Checks**

1. A test changes everything that happens after one moment: it removes PRs and flips endings. All features of the PRs that opened before that moment must stay the same.
2. A dbt test counts the repository history again with a slow and simple join for 300 PRs.
3. The label is empty when its window ends after the cutoff.
4. A second test counts every history feature again in plain Python, for all four groups.
5. The models are written for DuckDB and Snowflake. They run on DuckDB with the full dataset. The Snowflake run is planned.

**Left out:** title, text, size, files, stars, forks and followers. See [the data check](../data_check.md).

**Known limit:** the dataset stores only the last ending of a PR. A PR that closed, reopened and then merged looks open until the merge. This is a small trace of the future in the "still open" counts.
