# Review: save the replay and export the final tables

| Finding | Result |
| --- | --- |
| The export was a public file. With the PR number anyone could find the person behind a score | Nothing is published. The files stay in the workflow cache |
| The job could start before the replay was finished | It checks the files before it connects |
| The later endings of older PRs were not saved | They are saved too |
| The caches of the replay would be deleted after 7 days | The job `keep-cache` uses them |
| An empty table would stop the export with an unclear error | Fixed |

**Open:** nothing.
