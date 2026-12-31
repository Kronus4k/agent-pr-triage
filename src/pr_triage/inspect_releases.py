"""List the files, sizes and columns of each AIDev release. Reads only file headers."""
import json
import pathlib

import duckdb
from huggingface_hub import HfApi

RELEASES = ["hao-li/AIDev", "hao-li/AIDev-2.7M", "hao-li/AIDev-7.6M"]


def main() -> None:
    api = HfApi()
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs")
    result = {}
    for release in RELEASES:
        info = api.dataset_info(release, files_metadata=True)
        card = info.card_data.to_dict() if info.card_data else {}
        print(f"\n=== {release} revision {info.sha} license {card.get('license')} gated {info.gated}")
        files = [(s.rfilename, s.size) for s in info.siblings]
        result[release] = {"revision": info.sha, "license": card.get("license"), "files": {}}
        for name, size in files:
            print(f"{(size or 0) / 1e6:10.1f} MB  {name}")
            if not name.endswith(".parquet"):
                continue
            url = f"hf://datasets/{release}@{info.sha}/{name}"
            try:
                rows = con.execute("SELECT sum(num_rows) FROM parquet_file_metadata(?)", [url]).fetchone()[0]
                cols = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{url}')").fetchall()
            except duckdb.Error as error:
                print("            could not read:", str(error)[:200])
                continue
            columns = {c[0]: c[1] for c in cols}
            print(f"            rows {rows}  columns {columns}")
            result[release]["files"][name] = {"size": size, "rows": rows, "columns": columns}
    out = pathlib.Path("out")
    out.mkdir(exist_ok=True)
    (out / "releases.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
