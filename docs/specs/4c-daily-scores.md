# Spec 4c: daily scores in January 2027

**Status: written before any pull request (PR) of the period was opened.**

**Goal:** save a score for each new PR of an AI agent within about a day. For a PR that is still open at that time, the score cannot know the ending. The result is measured in April 2027.

**Why a third test.** A replay scores old PRs after the fact. Here the scores are saved day by day, with the time of the score.

| | |
| --- | --- |
| Repositories | the 100 in `models/live_repositories.csv` |
| PRs | opened from January 3 to January 31, 2027, UTC. Agents and opening state as in [spec 4b](4b-replay-test.md) |
| Model and limits | the locked file `models/replay_model.json.gz`. The hash of the file is saved with each score |
| When | each day at 03:41 UTC, from January 3 to February 2, 2027 |
| Output | `RAW.DAILY_SCORES` in Snowflake and a file in the workflow cache. Not public, because a PR number leads to a person |

## Each day

1. Read all agent PRs of the repositories since February 1, 2026 from GitHub. This takes about 15 minutes. The last hour is left out, because the search needs time to find new PRs. The next day finds them.
2. Build the features with the same dbt models as for the replay.
3. Score each PR of the period that has no score yet.
4. Save all scores. A score that is saved never changes.

Some PRs are merged within minutes. They get their score after their ending. The features count only what happened before each opening. One limit stays, as in the dataset: the agent of a PR comes from its text at the time of reading. The report shows apart how many scores were saved before the ending.

## What the job must not show

- It computes no label. The log shows counts of scores and flags only.
- It reads the PRs of Replay 2 (November 3 to December 5, 2026), because they are part of the history of the repositories. It does not save them, score them or show how they ended. The model and the limits of Replay 2 are locked already.

## How it is measured

On April 2, 2027 the last PR has its full 60 days. Then the endings are read once.

- Only saved scores count. Nothing is scored again.
- Measures, groups, baseline and rule for success are those of spec 4b, part 2. Main result: PRs that fit the agent rules with their text at opening.
- PRs without a saved score are counted. So are PRs whose score was saved after their ending.
- The result is reported as it is, also when it is weak.

## Checks

- The daily code gives the same scores as the code of the replay. A test compares both on invented PRs. The workflow `check-daily` compares them on all PRs of Replay 1.
- From January 5 on, the job stops when the earlier scores are gone. Otherwise it would score old PRs again with a new time. A person can start it by hand when there never were earlier scores.
- The job stops when the new file was not saved. It also stops before Snowflake when a score there is missing or different in the file.
- The job uses the code of one fixed commit, which the workflow names. Later changes on `main` cannot change the scores. A technical error may be corrected once it is written down.
- A trial uses PRs of January 1 and 2, 2027. Its scores go to another table and count for nothing.

**Known limits:** those of spec 4b. The history of authors in other repositories now has a gap of 9 to 10 months.
