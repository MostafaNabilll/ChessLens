# ChessLens

A chess analytics platform that pulls games from chess.com and reveals patterns the platform doesn't show you. Any chess.com player can enter their username and get a full analysis, and every player's data is kept between visits.

![Dashboard Overview](docs/dashboard_overview.png)

![Tilt Tracker](docs/dashboard_tilt.png)

## What It Does

Chess.com tells you your win rate and shows a rating graph. ChessLens answers the questions that actually matter, each page opening with a plain-language answer:

- **Losing streaks** Does losing three in a row make you lose more?
- **When to play** Win rate by day and time of day, in your own time zone
- **Openings** Which openings win, which cost you, and how they trend month to month
- **Opponents** Your score against stronger and weaker players compared with what the rating gap predicts, plus the players you've faced most
- **Sessions** How many games in one sitting gains or loses rating
- **Game review** Step through any game with time spent per move, then run Stockfish for accuracy, a winning-chances graph, and your biggest mistakes with the better move

## Multi-User

Enter any chess.com username. ChessLens downloads every public game in the background, so the page can be refreshed or closed and the work carries on. The username lives in the URL (`?user=hikaru`), so links are shareable and refreshes keep the right player. Returning players are updated automatically when their data is more than 12 hours old, and anyone can check for new games from the sidebar.

Data is stored in MotherDuck in production, so players and Stockfish analyses survive app restarts and redeploys. Locally it's a DuckDB file.

## Sample Findings (from 1,379 games)

- **Night chess is bad.** Monday night blitz: 14.3% win rate. Tuesday night blitz: 20%. Close the laptop after midnight.
- **Scotch Game is improving.** Rapid win rate went from 44% in January to 61% in March.
- **18% of bullet games lost on time.** Nearly one in five.
- **14-game win streak.** Had no idea until I ran the query.
- **51.5% as white, 48.8% as black.** Small gap, consistent with first-move advantage.

## How It Works

```
chess.com API --> Python (background job per player) --> raw_games
                                                            |
                                   dbt: bronze (view) --> silver (incremental) --> gold (views)
                                                                                      |
                                                                    Streamlit <-------+-----> Stockfish (on demand)
                                         Dagster: daily refresh of every player
```

A player's first sync downloads every monthly archive. After that only the newest stored month and anything later is fetched, so games from the end of last month aren't missed when the calendar rolls over. dbt then builds silver for that player alone (`--vars '{"username": ...}'`). Gold models are views, so adding a player never rebuilds anyone else's stats. Every view filters by username before any window function runs, so a page only touches that player's rows however many players are stored.

![dbt Lineage](docs/dbt_lineage.png)

![Dagster Run](docs/dagster_run.png)

## Stack

| Layer          | Tool                 | Why                                                         |
|----------------|----------------------|-------------------------------------------------------------|
| Ingestion      | Python + requests    | Background jobs, incremental by month, capped parallelism   |
| Storage        | DuckDB / MotherDuck  | DuckDB locally, MotherDuck in production for persistence    |
| Transformation | dbt-core             | Medallion architecture, incremental silver, 19 tests        |
| Orchestration  | Dagster              | Daily refresh of every tracked player, dbt integration      |
| Dashboard      | Streamlit + Plotly   | 7 pages, custom theme, URL-addressable players              |
| Engine         | Stockfish            | Shared engine process, Lichess accuracy formula             |

## Data Model

![ERD](docs/erd.png)

### Raw
`raw_games` holds chess.com's JSON, one row per game per tracked player. `players` records when each player was last synced and their newest archive month.

### Bronze
A view over `raw_games`. No transformations.

### Silver
`silver_games`: standard chess only (Chess960 and other variants are dropped), parsed into typed columns from the player's perspective. Incremental with `delete+insert` on `(username, game_id)`, so two tracked players who played each other each keep their own copy.

### Gold (views)

| Model                          | Question                                                    |
|--------------------------------|-------------------------------------------------------------|
| `gold_tilt_analysis`           | How many losses in a row came right before each game?       |
| `gold_time_of_day`             | Game-level times, bucketed in the visitor's time zone       |
| `gold_sessions`                | How many games should I play in one sitting?                |
| `gold_opening_summary`         | All-time results per opening                                |
| `gold_opening_trends`          | Which openings are improving or declining month to month?   |
| `gold_opponent_analysis`       | Score vs the Elo prediction by opponent strength            |
| `gold_time_control_comparison` | Ratings, results and favourite opening per time control     |

### Engine cache
`move_evaluations` stores Stockfish results per game, written by the dashboard. Each game is analysed once and shared by everyone who opens it.

## Setup

### Local

```bash
git clone https://github.com/MostafaNabilll/chesslens.git
cd chesslens
python -m venv venv
source venv/bin/activate  # Windows: .\venv\Scripts\Activate
pip install -r requirements.txt
```

Install Stockfish (`apt install stockfish`, `brew install stockfish`, or put the binary in `bin/`), then run from the project root:

```bash
streamlit run dashboard/app.py
```

With no configuration, data goes to `data/chesslens.duckdb`.

### Production on Streamlit Community Cloud

1. Create a free account at [motherduck.com](https://motherduck.com) and generate an access token.
2. In the Streamlit app settings, open **Secrets** and paste:
   ```toml
   CHESSLENS_DB_PATH = "md:chesslens"
   MOTHERDUCK_TOKEN = "your token"
   ```
3. Main file: `dashboard/app.py`. `packages.txt` installs Stockfish.

The database and tables are created on first start.

### Command line and Dagster

```bash
python ingestion/extract.py --username hikaru   # sync one player and build
python ingestion/extract.py --all               # update every stored player

cd dbt_chesslens && dbt build                   # run models and tests
dagster dev -m orchestration.definitions        # daily schedule at 06:00
```

## Project Structure

```
chesslens/
├── chesslens/                      # Shared code
│   ├── db.py                       # DuckDB / MotherDuck connections
│   ├── ingest.py                   # chess.com download, incremental by month
│   ├── pipeline.py                 # Background sync jobs and dbt runs
│   └── engine.py                   # Shared Stockfish process and scoring
├── dashboard/
│   ├── app.py                      # Player from URL, sync status, navigation
│   ├── data.py                     # Cached queries
│   ├── ui.py                       # Theme helpers and chart styling
│   ├── static/                     # Self-hosted Schibsted Grotesk
│   └── views/                      # The seven pages
├── dbt_chesslens/
│   ├── models/{bronze,silver,gold}/
│   ├── models/schema.yml           # Docs and column tests
│   └── tests/                      # Singular tests
├── ingestion/extract.py            # Command line entry point
├── orchestration/                  # Dagster assets and schedule
├── .streamlit/config.toml          # Theme
└── requirements.txt
```

## Key Design Decisions

**MotherDuck in production** - Streamlit Cloud's disk is wiped on every restart, which used to delete every player's data. MotherDuck is DuckDB as a service, so the same SQL and dbt adapter work with nothing to rewrite.

**Background jobs, player in the URL** - A backfill can take minutes. Running it in a thread and polling means a refresh or dropped connection no longer loses the player or the work.

**Gold as views** - With many players, rebuilding every gold table for each new player doesn't scale and briefly breaks other readers. Views always reflect silver, and DuckDB pushes the username filter below the window functions.

**Time zones at read time** - "Night chess is bad" only means something in the player's own time zone, so bucketing by hour happens in the dashboard using the browser's time zone.

**On-demand Stockfish** - One engine process with a lock, capped at depth 16 or a quarter second per position. Results are cached per game for everyone.

## Roadmap

- **Fine-tuned chess coaching model** - Train on top player data to generate personalized recommendations
