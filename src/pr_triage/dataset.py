"""Download AIDev files and expose them to DuckDB."""
import duckdb
from huggingface_hub import hf_hub_download

from pr_triage.settings import RELEASE, REVISION


def download(table: str) -> str:
    return hf_hub_download(RELEASE, f"{table}.parquet", repo_type="dataset", revision=REVISION)


def connect(*tables: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'; SET preserve_insertion_order=false")
    for table in tables:
        con.execute(f"CREATE VIEW {table}_file AS FROM read_parquet('{download(table)}')")
    return con
