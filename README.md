# agent-pr-triage

AI agents open pull requests (PRs) faster than people can review them. This project scores each new PR from an AI agent when it opens, so reviewers know which ones to check first.

**Status: in progress.** The data check, the first model tests and replay test 1 are done. No model is ready for use yet.

- Question: will this PR still be without a merge 60 days after it opened?
- The score never closes, blocks or hides a PR.
- [Data check](docs/data_check.md): which data is used and which fields would leak the answer.
- [First model](docs/first_model.md) and [model upgrade](docs/model_upgrade.md): at 80% precision no model clearly beats a simple rule.
- [Replay test 1](docs/replay_1.md): the goal of 60% precision is not reached. The flag is right in 54.9% of the cases. At 60% precision the model still finds more unmerged PRs than the simple rule, 38.0% against 17.6%. See also [the choice of the model](docs/replay_choice.md).

## Run the checks

```
uv sync --all-extras
uv run pytest
```

## Build the features on the sample

No account and no download of the full dataset is needed. The sample has 7,367 PRs from 150 repositories. Names are replaced with hashes. See [the rules](docs/specs/2b-visitor-sample.md).

```
uv run python -m pr_triage.build_local --sample
cd dbt
uv run dbt build
```

The result is the table `features.pr_features` in `data/pr_triage.duckdb`. The sample shows how the code works. It is too small to measure a model.

## Data credit

The history comes from the [AIDev dataset](https://huggingface.co/datasets/hao-li/AIDev) by Hao Li, Haoxiang Zhang and Ahmed E. Hassan, license [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Papers: [The Rise of AI Teammates in Software Engineering 3.0](https://arxiv.org/abs/2507.15003) and [AIDev: Studying AI Coding Agents on GitHub](https://arxiv.org/abs/2602.09185). This project selects rows, adds a label and builds features from it.
