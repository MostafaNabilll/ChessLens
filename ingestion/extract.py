"""
ChessLens command line: download a player's games and build their stats.

Usage:
    python ingestion/extract.py --username hikaru          # new games only (everything on first run)
    python ingestion/extract.py --username hikaru --no-dbt # download only
    python ingestion/extract.py --all                      # update every player in the database
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from chesslens import ingest, pipeline  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Download chess.com games into ChessLens")
    parser.add_argument("--username", default=os.getenv("CHESS_USERNAME"), help="chess.com username")
    parser.add_argument("--all", action="store_true", help="Update every player already in the database")
    parser.add_argument("--no-dbt", action="store_true", help="Skip the dbt step")
    args = parser.parse_args()

    ingest.ensure_tables()
    players = ingest.known_players() if args.all else [args.username]
    if not players or not players[0]:
        sys.exit("Give --username, set CHESS_USERNAME, or use --all")

    def progress(done, total, label):
        if label:
            print(f"  {label} ({done + 1}/{total})")

    for username in players:
        print(f"{username}:")
        added = ingest.sync(username, progress=progress)
        print(f"  {added} new games")

    if not args.no_dbt:
        print("Running dbt...")
        pipeline.run_dbt(None if args.all or not pipeline.models_ready() else ingest.normalize(players[0]))
        print("Done.")


if __name__ == "__main__":
    main()
