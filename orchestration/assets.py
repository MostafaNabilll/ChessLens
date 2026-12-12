import os
import sys
from pathlib import Path

from dagster import AssetExecutionContext, asset
from dagster_dbt import DbtCliResource, dbt_assets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chesslens import ingest  # noqa: E402

DBT_PROJECT_DIR = Path(__file__).resolve().parent.parent / "dbt_chesslens"
DBT_PROFILES_DIR = DBT_PROJECT_DIR
DBT_MANIFEST_PATH = DBT_PROJECT_DIR / "target" / "manifest.json"


@asset(group_name="ingestion")
def raw_games(context: AssetExecutionContext):
    """Download new games for every player anyone has looked up, plus CHESS_USERNAME."""
    ingest.ensure_tables()
    players = set(ingest.known_players())
    if os.getenv("CHESS_USERNAME"):
        players.add(ingest.normalize(os.getenv("CHESS_USERNAME")))
    failed = []
    for username in sorted(players):
        try:
            added = ingest.sync(username)
            context.log.info(f"{username}: {added} new games")
        except Exception as exc:  # one bad account shouldn't stop the others
            failed.append(username)
            context.log.warning(f"{username}: {exc}")
    if players and len(failed) == len(players):
        raise RuntimeError("Every player failed to sync")


# raw_games is mapped to the dbt source in schema.yml (meta.dagster.asset_key),
# so Dagster runs ingestion before dbt.
@dbt_assets(manifest=DBT_MANIFEST_PATH)
def chesslens_dbt_assets(context: AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()
