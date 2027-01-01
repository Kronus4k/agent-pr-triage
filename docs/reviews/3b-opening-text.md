# Review: collecting the opening state

A second review with fresh context ran failing examples. It found no blocker. All six larger findings were fixed before the full collection.

| Finding | Result |
| --- | --- |
| The log showed endings of PRs from the test period | No endings from January are printed any more. The spec names the one table that did |
| A dropped connection stopped the whole run | It now counts as no answer and is asked again. Test added |
| A partial answer with an error was saved as unknown | It is asked again. Test added |
| A second attempt of the same workflow run could not save its work | The cache key has the attempt number |
| The workflow cache is not private | Written in the spec |
| Some text facts missed common cases, for example "Upgrade to React 19" | Patterns corrected. 8 examples added to the test |

**Accepted limits**

- An edit in the first minute counts as the first version.
- A PR with more than 20 rename or draft events can be unknown.
- The text patterns have not run on Snowflake yet.
