# Spec 2b: sample for visitors

**Goal:** anyone can build and test the features in a few minutes. No account and no download is needed.

**Input:** the full dataset, in the workflow `make-sample`. **Output:** four small Parquet files in `sample/`.

**Rules**

1. Take 150 random repositories with 20 to 150 agent PRs each, with all their agent PRs.
2. Replace every name of a person, an owner and a repository with a hash. The hash uses a random key that is deleted after the run. So a list of known names cannot undo it.
3. Give PRs, repositories and people new numbers. The new PR number is the position of the PR among the agent PRs of its repository. The old numbers lead to the real page on GitHub.
4. Move all times of a repository later by the same whole number of weeks, at most 4. The hour and the weekday stay the same. A move to an earlier date would make unfinished label windows look finished. Account dates keep only the month.
5. Keep the names of the agents' bot accounts. They belong to products. Other bots get a hash that ends with `[bot]`.
6. Keep no title and no text.

**Checks:** a test makes a sample from invented data. It looks for each real name and number in the output. CI builds and tests all features on the sample.

**Limits**

- The full dataset is public. Someone who has it could still match the minutes and seconds of the PRs. The sample keeps names out of this repository. It does not make the data anonymous.
- Some PRs open after the dataset cutoff, because their times moved. Their label is unknown, so they do no harm.
- The history of an author only covers the 150 repositories. The sample shows how the code works. It is not for measuring a model.
