# Review: visitor sample

A second review with fresh context built the sample and read the files. It stopped the merge with two blockers. All findings are fixed. The sample was made again.

| Finding | Result |
| --- | --- |
| The commands in the README failed in a fresh copy | Corrected. CI now runs the same commands |
| The real PR numbers were in the sample | Each PR has a new number. The test checks it |
| Moving times to an earlier date could make a label look known | Times only move later |
| The privacy test failed by chance in 7 of 150 runs | It now searches for words that a hash cannot hold |
| Other bots kept their names | Only the agents' own accounts keep them |
