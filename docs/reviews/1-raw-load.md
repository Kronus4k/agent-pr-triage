# Review: raw load

A second review with fresh context found no blocker. It read the Snowflake SQL, but could not run it.

| Finding | Result |
| --- | --- |
| A failed load left a large extra table | The extra table is always dropped. A test checks it |
| A failure during the first load could leave an empty live table | One statement now replaces the live table |
| The smoke test printed the service login in a public log | Column removed |
| The warehouse name was matched with a wildcard | Only the exact name counts. A test checks it |
| The guard sees a credit limit, but not its action | Fixed. The guard now reads the limit, its size and its action |

**Open:** the load has not run on Snowflake yet. Merging this branch starts it.
