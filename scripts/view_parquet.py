"""Launch a local DuckDB browser UI for the processed Lichess datasets."""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = PROJECT_ROOT / "data" / "interim" / "lichess_viewer.duckdb"


def parquet_glob(dataset: str) -> str:
    path = PROJECT_ROOT / "data" / "processed" / dataset / "**" / "*.parquet"
    return path.as_posix().replace("'", "''")


def available_datasets() -> list[str]:
    preferred = [
        "games_flagged",
        "games_analysis",
        "moves_flagged",
        "moves_analysis",
        "moves_model",
        "moves_stockfish",
        "moves_model_enriched",
    ]
    datasets = [
        name
        for name in preferred
        if any((PROJECT_ROOT / "data" / "processed" / name).rglob("*.parquet"))
    ]
    # Compatibility with outputs created before games_flagged was introduced.
    legacy_games = PROJECT_ROOT / "data" / "processed" / "games"
    if "games_flagged" not in datasets and any(legacy_games.rglob("*.parquet")):
        datasets.append("games")
    return datasets


def create_views(connection: duckdb.DuckDBPyConnection) -> list[str]:
    datasets = available_datasets()
    if not datasets:
        raise FileNotFoundError("no processed Parquet datasets were found")
    for name in datasets:
        connection.execute(
            f"""
            CREATE OR REPLACE VIEW {name} AS
            SELECT *
            FROM read_parquet('{parquet_glob(name)}', hive_partitioning = true)
            """
        )
    return datasets


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the views and print row counts without launching the browser UI",
    )
    args = parser.parse_args()

    connection = duckdb.connect(str(DATABASE_PATH))
    datasets = create_views(connection)

    if args.check:
        for name in datasets:
            count = connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            print(f"{name}: {count:,} rows")
        return

    connection.execute("INSTALL ui")
    connection.execute("LOAD ui")
    result = connection.execute("CALL start_ui()").fetchall()
    print("DuckDB UI started locally.")
    if result:
        print(result[0][0])
    try:
        input("Keep this window open. Press Enter to stop the viewer...")
    finally:
        connection.execute("CALL stop_ui_server()")
        connection.close()


if __name__ == "__main__":
    main()
