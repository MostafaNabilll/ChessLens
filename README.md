# ChessLens

A chess analytics platform that pulls games from chess.com and shows the patterns chess.com doesn't. Enter any chess.com username and get a full breakdown of how you play, on desktop or phone. Every player's games and analyses are kept between visits.

![Dashboard Overview](docs/dashboard_overview.png)

![Game Review](docs/dashboard_review.png)

## What It Does

Chess.com gives you a win rate and a rating graph. ChessLens answers the questions behind them. Every page opens with the answer in one plain sentence, then the chart that backs it up.

- **Overview** Current and peak rating per time control, win/draw/loss split, rating over time, streaks, results with white and black, and how often you lose on time
- **My card** A shareable image of your year in chess: your piece (from the time control you play most) and nickname (from when you play), games, days played, peak rating, best opening with white and with black, and a calendar. The same fields for every player, so cards can be compared
- **Activity** A GitHub-style calendar of every day you played, games per day, week or month split by bullet, blitz and rapid, and the time controls you actually play
- **Losing streaks** Whether losing three in a row makes you lose more
- **When to play** Your week hour by hour, coloured by how much you play or how often you win, in your own time zone
- **Openings** Which openings win, which cost you, and how each one trends month to month
- **Opponents** How often you win, draw and lose against lower, similar and higher-rated players, and the players you've faced most
- **Sessions** How many games in one sitting gains or loses rating
- **Game review** Replay any game with time spent per move, then run Stockfish: every move gets a badge on the board (best, excellent, good, inaccuracy, mistake, blunder), mistakes show the better move as an arrow, and a scoresheet, mistake list, accuracy summary and winning-chances graph sit alongside

## Multi-User

Enter any chess.com username. ChessLens downloads every public game in the background, so the page can be refreshed or closed and the work carries on. The username lives in the URL (`?user=hikaru`), so links can be shared and refreshes keep the right player. Returning players are updated automatically when their data is more than 12 hours old, and anyone can check for new games from the sidebar.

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
                     Refresh: on visit, when a player's data is over 12 hours old
```

A player's first sync downloads every monthly archive. After that only the newest stored month and anything later is fetched, so games from the end of last month aren't missed when the calendar rolls over. dbt then builds silver for that player alone (`--vars '{"username": ...}'`). Gold models are views, so adding a player never rebuilds anyone else's stats. Every view filters by username before any window function runs, so a page only touches that player's rows however many players are stored.

When a deploy changes any dbt model, the app notices on startup and rebuilds the models once, so the database never runs on outdated SQL.

Updates are triggered by the players themselves. When someone opens the app and their data is more than 12 hours old, a background sync starts while the page keeps showing what is stored. Players who never come back cost nothing. The same pipeline is also wired into Dagster, with a daily schedule that refreshes every stored player. It runs locally on demand and is not deployed, because refreshing inactive players would spend database compute for nothing.

![dbt Lineage](docs/dbt_lineage.png)

![Dagster Run](docs/dagster_run.png)

## Stack

| Layer          | Tool                 | Why                                                          |
|----------------|----------------------|--------------------------------------------------------------|
| Ingestion      | Python + requests    | Background jobs, incremental by month, capped parallelism    |
| Storage        | DuckDB / MotherDuck  | DuckDB locally, MotherDuck in production for persistence     |
| Transformation | dbt-core             | Medallion architecture, incremental silver, 19 tests         |
| Orchestration  | In-app + Dagster     | Refresh on visit in production; Dagster job for local runs   |
| Dashboard      | Streamlit + Plotly   | 9 pages, custom light and dark theme, phone layout           |
| Engine         | Stockfish            | One shared engine process over UCI, works on every OS        |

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
| `gold_opponent_analysis`       | Wins, draws and losses by opponent strength                 |
| `gold_time_control_comparison` | Ratings, results and favourite opening per time control     |

### Engine cache
`move_evaluations` stores Stockfish results per move: evaluation, best move, classification and accuracy. Written by the dashboard, each game is analysed once and reused by everyone who opens it.

## Setup

### Local

```bash
git clone https://github.com/MostafaNabilll/chesslens.git
cd chesslens
python -m venv venv
source venv/bin/activate  # Windows: .\venv\Scripts\Activate
pip install -r requirements.txt
```

Install Stockfish (`apt install stockfish`, `brew install stockfish`, or put `stockfish.exe` in `bin/` on Windows), then run from the project root:

```bash
streamlit run dashboard/app.py
```

With no configuration, data goes to `data/chesslens.duckdb`. To try it on your phone, open the Network URL that Streamlit prints while on the same Wi-Fi.

### Production on Streamlit Community Cloud

1. Create a free account at [motherduck.com](https://motherduck.com) and generate an access token.
2. In the Streamlit app settings, open **Secrets** and paste:
   ```toml
   CHESSLENS_DB_PATH = "md:chesslens"
   MOTHERDUCK_TOKEN = "your token"
   ```
3. Main file: `dashboard/app.py`. `packages.txt` installs Stockfish.

The database, tables and models are created on first start.

### Command line and Dagster

```bash
python ingestion/extract.py --username hikaru   # sync one player and build
python ingestion/extract.py --all               # update every stored player

cd dbt_chesslens && dbt build                   # run models and tests
dagster dev -m orchestration.definitions        # Dagster UI, optional daily schedule
```

## Project Structure

```
chesslens/
├── chesslens/                      # Shared code
│   ├── db.py                       # DuckDB / MotherDuck connections
│   ├── ingest.py                   # chess.com download, incremental by month
│   ├── pipeline.py                 # Background sync jobs, dbt runs, model rebuild on deploy
│   ├── engine.py                   # Stockfish over UCI, move classification, accuracy
│   ├── card.py                     # Year card numbers
│   └── card_render.py              # Year card image (Pillow)
├── assets/card/                    # Card font and piece shapes
├── dashboard/
│   ├── app.py                      # Player from URL, sync status, navigation
│   ├── data.py                     # Cached queries
│   ├── ui.py                       # Theme, chart styling, phone layout
│   ├── static/                     # Self-hosted Schibsted Grotesk
│   └── views/                      # The nine pages
├── dbt_chesslens/
│   ├── models/{bronze,silver,gold}/
│   ├── models/schema.yml           # Docs and column tests
│   └── tests/                      # Singular tests
├── ingestion/extract.py            # Command line entry point
├── orchestration/                  # Dagster assets and schedule (local, not deployed)
├── tests/                          # Python tests (pytest)
├── .streamlit/config.toml          # Theme
└── requirements.txt
```

## Key Design Decisions

**MotherDuck in production** - Streamlit Cloud's disk is wiped on every restart, which used to delete every player's data. MotherDuck is DuckDB as a service, so the same SQL and dbt adapter work with nothing to rewrite.

**Background jobs, player in the URL** - A backfill can take minutes. Running it in a thread and polling means a refresh or dropped connection no longer loses the player or the work.

**Gold as views** - With many players, rebuilding every gold table for each new player doesn't scale and briefly breaks other readers. Views always reflect silver, and DuckDB pushes the username filter below the window functions.

**Time zones at read time** - "Night chess is bad" only means something in the player's own time zone, so bucketing by hour happens in the dashboard using the browser's time zone.

**On-demand Stockfish** - One engine process with a lock, capped at depth 16 or a quarter second per position, driven over plain UCI pipes so it runs the same on Windows, macOS and Linux. Results are cached per game for everyone.

**One card for everyone** - The year card only uses numbers every player has, so no slot ever sits empty or changes meaning between players. It is drawn with Pillow, which needs no system libraries on Streamlit Cloud.

**Facts, not predictions** - Every chart shows what happened in the player's own games. Comparisons only appear once there are enough games to mean something.

## Roadmap

- **Fine-tuned chess coaching model** - Train on top player data to generate personalized recommendations

## Credits

Card font: Bricolage Grotesque, SIL Open Font License (assets/card/OFL.txt). Chess piece shapes by Colin M.L. Burnett, BSD licence.
