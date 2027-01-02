# Review: collecting the PRs of the replay

A second review with fresh context read the collector before it read any PR of the replay. It found no blocker.

| Finding | Result |
| --- | --- |
| The search had no fixed order, so a PR could be missing without a trace | The search is sorted by opening time. Different PRs are counted and compared with the number that GitHub gives |
| A short error could remove a whole repository | Only the clear answer "not found" removes one. Everything else is asked again, then the run stops |
| Another repository could have an old name | The id must be the same as in the dataset |
| Older open PRs without an answer would look open forever | They are asked again. The run stops without a complete answer |
| An empty entry looked like a PR that does not fit the rules | It now counts as missing |
| Many missing PRs in one repository could hide in the total | Each repository is checked |

**Open:** nothing.
