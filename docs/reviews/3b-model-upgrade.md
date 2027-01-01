# Review: model upgrade

A second review with fresh context read the code before any model ran on real data. It found no leak from the test period and no wrong row order.

| Finding | Result |
| --- | --- |
| A half-finished text collection could choose settings or use up the final test | The run stops when GitHub was asked for less than 99% of the PRs. Test added |
| TabICLv2 learns from 10,000 PRs, the other models from all | Written in the spec. LightGBM on the same 10,000 PRs is in the report |
| Two tests did not notice mixed-up rows | They now compare each row with its own text and its own ending |
| Old embeddings could mix with new ones | Each model has its own folder |
| A late failure could lose the chosen settings | They are printed after each model |
| One group of spec 3 was missing in the report | Added |
