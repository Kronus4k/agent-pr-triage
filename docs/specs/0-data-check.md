# Spec 0: data check

**Goal:** decide if the AIDev dataset can support version 1 before any model is built.

**Inputs:** AIDev v5 from Hugging Face, pinned to one commit. A random sample of 400 PRs per agent from the GitHub API, read only.

**Output:** [docs/data_check.md](../data_check.md). The workflow `data-check` prints the same numbers and saves them as an artifact.

**Checks**

1. A PR stays only when its full window fits before the dataset cutoff. Merged PRs follow the same rule.
2. The label is "no merge within 60 days after opening". The number of days is one setting in `dbt/dbt_project.yml`.
3. The report compares 14, 30 and 60 days.
4. Each possible feature gets a verdict: known at opening, or not.
5. The output holds no usernames.
