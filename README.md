# ChessLens

ChessLens shows the patterns in your chess.com games that chess.com doesn't. Type any chess.com username and you get a full breakdown of how that player plays: when they win, which openings work for them, how they react to a losing streak. It works on desktop and phone, and every player's games and engine analyses are saved between visits.

**Live app:** [chesslensanalysis.streamlit.app](https://chesslensanalysis.streamlit.app)

![Dashboard Overview](docs/dashboard_overview.png)

![Game Review](docs/dashboard_review.png)

## What it does

Chess.com gives you a win rate and a rating graph. ChessLens answers the questions behind them. Every page opens with the answer in one plain sentence, followed by the chart that backs it up.

- **Overview** Current and peak rating per time control, wins, draws and losses, rating over time, streaks, results with white and with black, and how often you lose on time
- **My card** A shareable image of your year in chess. Your piece comes from the time control you play most and your nickname from the hours you play. It also shows games, days played, peak rating, and your most played opening with each colour. Every card has the same fields, so friends can compare theirs
- **Activity** A GitHub-style calendar of the days you played, and games per day, week or month split by bullet, blitz and rapid
- **Losing streaks** Whether losing three in a row makes your next game worse
- **When to play** Your week hour by hour, coloured by how much you play or how often you win, in your own time zone
- **Openings** Which openings win and which cost you, with white and with black, and how each one changes month to month
- **Opponents** How you do against lower, similar and higher rated players, and the people you've faced most
- **Sessions** How many games in one sitting gains or loses you rating
- **Game review** Replay any game with the time spent on each move, then run Stockfish on it. Each move gets a badge on the board (best, excellent, good, inaccuracy, mistake, blunder), mistakes show the better move as an arrow, and you get a scoresheet, a list of your mistakes, an accuracy summary and a winning-chances graph

## Any player, any time

Anyone can enter any chess.com username. ChessLens downloads all of that player's public games in the background, so closing or refreshing the page doesn't stop the download. The username is part of the link (`?user=hikaru`), so a link opens the same player for whoever clicks it.

When a player comes back and their data is more than 12 hours old, ChessLens fetches their new games while still showing the stored ones. Anyone can also press "Check for new games" in the sidebar.

In production the data lives in MotherDuck, so players and Stockfish analyses survive restarts and redeploys. Locally it is a single DuckDB file.

## What a year of my own games shows

I played 3,734 games on chess.com in 2026, on 272 of the 337 days since my first game of the year. That includes a 91-day streak and 168 games on 11 December alone. Here is what the data says about me, taken from ChessLens on 13 December 2026.

- **Losing streaks don't tilt me.** After three losses in a row I win 57% of the next game (104 games), against 50% overall. I expected the opposite.
- **In bullet, the clock beats me more than my opponents' moves do.** 19% of my bullet games end with my time running out. That's about one game in five, and four in ten of my bullet losses. In blitz it's 6%.
- **Matchmaking does its job.** 1,300 of my 1,353 blitz games were against someone within 50 rating points, and against them I win exactly 50%.
- **No first-move advantage at my level.** I win 50% with white and 51% with black, over about 1,860 games each.
- **Streaks are longer than they feel.** My best run was 14 wins in a row, my worst 8 losses.

The patterns I expected, tilt and an edge with white, didn't show up across a full year. The one that did is time: nearly half my bullet losses come from the clock, not the board. That's also the cheapest thing to fix, by playing bullet with an increment or playing less of it.

## How it works

In plain terms: the app downloads a player's games from chess.com, cleans them into tables, computes the stats with SQL, and draws them. Stockfish only runs when someone asks to review a game.

```
chess.com API --> Python (background job per player) --> raw_games
                                                            |
                                   dbt: bronze (view) --> silver (incremental) --> gold (views)
                                                                                      |
                                                                    Streamlit <-------+-----> Stockfish (on demand)
                     Refresh: on visit, when a player's data is over 12 hours old
```

The first sync downloads every monthly archive. After that, only the newest stored month and anything later is fetched, which also catches games played at the end of last month. dbt then builds silver for that one player (`--vars '{"username": ...}'`). If a sync finds nothing new, dbt doesn't run at all.

Gold models are views, so a new player never triggers a rebuild of anyone else's stats. Each view filters by username before any window function runs, so a page reads only that player's rows, however many players are stored.

When a deploy changes a dbt model, the app compares a hash of the model SQL on startup and rebuilds the models once, so the database never runs on outdated SQL.

Players trigger their own updates by visiting, and players who never come back cost nothing. The same pipeline is also wired into Dagster with a daily schedule that refreshes every stored player. That job runs locally on demand and isn't deployed, because refreshing inactive players would spend database compute for no one.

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

## Data model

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

## Project structure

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

## Key design decisions

**MotherDuck in production.** Streamlit Cloud wipes its disk on every restart, which used to delete every player's data. MotherDuck is hosted DuckDB, so the same SQL and the same dbt adapter work unchanged.

**Background jobs and the player in the URL.** A first download can take minutes. It runs in a thread and the page polls its progress, so a refresh or a dropped connection loses neither the player nor the work.

**Gold as views.** Rebuilding every gold table for each new player doesn't scale, and it briefly breaks the pages other players are reading. Views always reflect silver, and DuckDB pushes the username filter below the window functions, which I checked with `EXPLAIN`.

**Time zones at read time.** "Night chess is bad" only means something in the player's own time zone. Hours are bucketed in the dashboard using the browser's time zone, not in the database.

**Stockfish on demand.** One shared engine process behind a lock, capped at depth 16 or a quarter second per position. It talks to Stockfish over plain UCI pipes, so it runs the same on Windows, macOS and Linux. Each game is analysed once and the result is reused by everyone who opens it.

**One card layout for every player.** The year card only uses numbers that every player has, so a slot never sits empty or means something different from one player to the next. Pillow draws it, which needs no system libraries on Streamlit Cloud.

**Only what happened.** Every chart describes the player's own past games; nothing is predicted. A comparison only appears once there are enough games behind it.

## Roadmap

- **Coach (in progress).** Ask questions about your own games in plain English, such as "do I lose more with black after midnight?". An agent answers by querying the gold models through guarded, read-only SQL tools.

## Credits

Card font: Bricolage Grotesque, SIL Open Font License (assets/card/OFL.txt). Chess piece shapes by Colin M.L. Burnett, BSD licence.
