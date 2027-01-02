# Spec 6: save the replay and export the final tables

**Goal:** the PRs, scores and real endings of a replay are in Snowflake. All final tables also exist as Parquet files before the Snowflake trial ends.

1. Load the three files of the replay into `PR_TRIAGE_DB.RAW`. The job stops before it connects when one file is missing.
2. Export the features, the labels, the opening texts and the replay tables. The number of rows must be the same.
3. Keep the files in the workflow cache. A job uses them every 3 days, so GitHub does not delete them.

The files are not published. A PR number leads to a person, so a public score for each PR would be a score of a person. Anyone can build the features again with DuckDB from the public dataset.

A replay needs this job once, after it is measured. For Replay 2 it starts by itself on February 4, 2027, about 9 hours after the replay starts. It starts again on February 5. The second run writes the same tables again, in case the first one failed. It can also be started by hand with the input 2.

**Two kinds of id.** `REPLAY_1_PRS` and `REPLAY_1_SCORES` have the ids of the GitHub API. `REPLAY_1_ENDINGS` and the features have the ids of the dataset. Never join the two by id: unrelated PRs can have the same number. Join by repository and PR number.
