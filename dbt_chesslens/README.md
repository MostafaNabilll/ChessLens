# ChessLens dbt Project

Medallion models on DuckDB (MotherDuck in production) for the ChessLens dashboard.

## Lineage

![ChessLens Lineage](../docs/dbt_lineage.png)

## Layers

| Layer  | Materialization | Models |
|--------|-----------------|--------|
| Bronze | view            | `bronze_raw_games`: raw chess.com JSON, one row per game per tracked player |
| Silver | incremental     | `silver_games`: standard chess only, typed, from the player's perspective |
| Gold   | view            | `gold_tilt_analysis`, `gold_time_of_day`, `gold_sessions`, `gold_opening_summary`, `gold_opening_trends`, `gold_opponent_analysis`, `gold_time_control_comparison` |

## Running

```bash
cd dbt_chesslens
dbt build                                              # everything, with tests
dbt run --select silver_games --vars '{"username": "hikaru"}'   # one player's new games
dbt build --full-refresh                               # rebuild silver from scratch
```

The database comes from `CHESSLENS_DB_PATH` (default `../data/chesslens.duckdb`). Set it to `md:chesslens` with `MOTHERDUCK_TOKEN` to use MotherDuck.

## Design notes

**Incremental silver, per player.** New rows are found with an anti-join on `(username, game_url)` and merged with `delete+insert` on `(username, game_id)`. The optional `username` var limits a run to one player, which is what the dashboard uses after a sync.

**Gold as views.** Aggregations always reflect silver, a new player never triggers a rebuild of everyone else, and readers never hit a half-rebuilt table. DuckDB pushes `WHERE username = ?` below the window functions, so each query only scans one player.

**Tilt streaks break after an hour.** A streak carries over only if the previous game ended less than an hour earlier.

**Session rating change starts before the first game.** `rating_start` is the rating before the session's first game, so a one-game session still shows its rating change.

## Tests

19 tests: column tests in `models/schema.yml` (not null, accepted values) and singular tests in `tests/` for one row per player and game, and for session rating arithmetic.
