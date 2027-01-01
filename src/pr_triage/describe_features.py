"""Print how often each feature is empty and how the share of unmerged PRs moves with it. No names."""
import os

import duckdb

from pr_triage.features import CATEGORIES, FEATURES
from pr_triage.settings import ROOT


def main() -> None:
    con = duckdb.connect(os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb")), read_only=True)
    print(con.execute("""SELECT count(*), count(is_not_merged), avg(is_not_merged) FROM features.pr_features""").fetchone())
    print("| feature | empty | lowest quarter | 2 | 3 | highest quarter |\n|" + " --- |" * 6)
    for name in FEATURES:
        if name in CATEGORIES:
            continue
        empty = con.execute(f"SELECT avg(({name} IS NULL)::INT) FROM features.pr_features").fetchone()[0]
        shares = dict(con.execute(f"""SELECT q, avg(is_not_merged) FROM (SELECT is_not_merged, ntile(4) OVER (ORDER BY
            {name}, pr_id) q FROM features.pr_features WHERE label_is_known AND {name} IS NOT NULL) GROUP BY 1""").fetchall())
        print(f"| {name} | {empty:.1%} | " + " | ".join(f"{shares.get(q, 0):.1%}" for q in range(1, 5)) + " |")


if __name__ == "__main__":
    main()
