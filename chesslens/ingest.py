"""
Chess.com ingestion.

A player's first sync downloads every monthly archive. Later syncs re-download
only the newest stored month and anything after it, so games played at the end
of last month are not missed when the calendar rolls over.

API docs: https://www.chess.com/news/view/published-data-api
"""
import json
import re
import threading
import time

import duckdb

import pandas as pd
import requests

from chesslens import db

MAX_GAMES = 20_000  # first sync stops after the most recent ~20,000 games
BASE_URL = "https://api.chess.com/pub"
HEADERS = {"User-Agent": "ChessLens/2.0 (github.com/MostafaNabilll/chesslens)"}
USERNAME_PATTERN = re.compile(r"[a-z0-9_-]{3,25}")


class PlayerNotFound(Exception):
    pass


def normalize(username: str) -> str:
    return (username or "").strip().lower()


def is_valid_username(username: str) -> bool:
    return bool(USERNAME_PATTERN.fullmatch(normalize(username)))


_tables_ready = False
_tables_lock = threading.Lock()


def ensure_tables() -> None:
    """Create the raw tables once per process. Running DDL from several threads at once
    makes DuckDB raise write-write conflicts, so it's guarded."""
    global _tables_ready
    if _tables_ready:
        return
    with _tables_lock:
        if _tables_ready:
            return
        _create_tables()
        _tables_ready = True


def with_retry(fn, attempts: int = 5):
    """Retry a write that lost an optimistic-concurrency race with another player's sync."""
    for attempt in range(attempts):
        try:
            return fn()
        except duckdb.TransactionException:
            if attempt == attempts - 1:
                raise
            time.sleep(0.2 * (attempt + 1))


def _create_tables() -> None:
    with db.connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS raw_games (
                game_url TEXT,
                game_json JSON,
                username TEXT,
                ingested_at TIMESTAMP
            )
        """)
        # Databases created before v2 have no ingested_at column
        conn.execute("ALTER TABLE raw_games ADD COLUMN IF NOT EXISTS ingested_at TIMESTAMP")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS players (
                username TEXT,
                latest_archive TEXT,
                last_synced_at TIMESTAMP
            )
        """)
        # True when the first sync stopped at MAX_GAMES and older archives were skipped
        conn.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS capped BOOLEAN")


def _get(url: str) -> dict:
    response = requests.get(url, headers=HEADERS, timeout=30)
    if response.status_code == 404:
        raise PlayerNotFound(url)
    if response.status_code == 429:
        time.sleep(5)
        response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def player_exists(username: str) -> bool:
    try:
        _get(f"{BASE_URL}/player/{normalize(username)}")
        return True
    except PlayerNotFound:
        return False


def get_archives(username: str) -> list[str]:
    return _get(f"{BASE_URL}/player/{username}/games/archives").get("archives", [])


def archive_key(archive_url: str) -> str:
    """'.../games/2025/03' -> '2025/03', which sorts by date as a string."""
    return archive_url.rstrip("/")[-7:]


def archive_label(archive_url: str) -> str:
    year, month = archive_key(archive_url).split("/")
    return time.strftime("%B %Y", time.strptime(f"{year}-{month}", "%Y-%m"))


def latest_archive(username: str):
    df = db.query("SELECT max(latest_archive) AS a FROM players WHERE username = ?", [username])
    value = df["a"].iloc[0]
    return None if pd.isna(value) else value


def known_players() -> list[str]:
    return db.query("SELECT DISTINCT username FROM players ORDER BY 1")["username"].tolist()


def last_synced(username: str):
    df = db.query("SELECT max(last_synced_at) AS t FROM players WHERE username = ?", [username])
    value = df["t"].iloc[0]
    return None if pd.isna(value) else value


def insert_games(games: list[dict], username: str) -> int:
    rows = [
        {"game_url": g["url"], "game_json": json.dumps(g), "username": username}
        for g in games if g.get("url")
    ]
    if not rows:
        return 0
    incoming = pd.DataFrame(rows).drop_duplicates("game_url")
    return with_retry(lambda: _insert(incoming, username))


def _insert(incoming: pd.DataFrame, username: str) -> int:
    with db.connect() as conn:
        conn.register("incoming", incoming)
        before = conn.execute("SELECT count(*) FROM raw_games WHERE username = ?", [username]).fetchone()[0]
        conn.execute("""
            INSERT INTO raw_games (game_url, game_json, username, ingested_at)
            SELECT i.game_url, i.game_json::JSON, i.username, now()
            FROM incoming i
            WHERE NOT EXISTS (
                SELECT 1 FROM raw_games r
                WHERE r.username = i.username AND r.game_url = i.game_url
            )
        """)
        after = conn.execute("SELECT count(*) FROM raw_games WHERE username = ?", [username]).fetchone()[0]
        conn.unregister("incoming")
    return after - before


def _save_player(username: str, newest_archive, capped: bool) -> None:
    def write():
        with db.connect() as conn:
            conn.execute("BEGIN")
            conn.execute("DELETE FROM players WHERE username = ?", [username])
            conn.execute(
                "INSERT INTO players (username, latest_archive, last_synced_at, capped) VALUES (?, ?, now(), ?)",
                [username, newest_archive, capped],
            )
            conn.execute("COMMIT")
    with_retry(write)


def was_capped(username: str) -> bool:
    c = db.query("SELECT bool_or(capped) AS c FROM players WHERE username = ?", [username])["c"].iloc[0]
    # Players stored before the cap existed have NULL here, which pandas returns as pd.NA
    return False if pd.isna(c) else bool(c)


def sync(username: str, progress=None) -> int:
    """Download new games for one player. Returns how many new games were stored.

    The first sync walks back from the newest month and stops once MAX_GAMES games are stored,
    so a player with a huge history (60,000+ games) can't flood the database. Later syncs only
    fetch the newest stored month and anything after it.

    progress(done, total, label) is called after each monthly archive.
    """
    username = normalize(username)
    ensure_tables()
    archives = sorted(get_archives(username), key=archive_key)
    since = latest_archive(username)
    if since is None:
        todo, capped = list(reversed(archives)), False  # newest first
    else:
        todo, capped = [a for a in archives if archive_key(a) >= since], was_capped(username)

    added = seen = 0
    for i, archive_url in enumerate(todo):
        if progress:
            progress(i, len(todo), archive_label(archive_url))
        games = _get(archive_url).get("games", [])
        added += insert_games(games, username)
        seen += len(games)
        time.sleep(0.2)  # chess.com asks for serial, unhurried requests
        if since is None and seen >= MAX_GAMES and i < len(todo) - 1:
            capped = True
            break

    newest = archive_key(archives[-1]) if archives else since
    _save_player(username, newest, capped)
    if progress:
        progress(len(todo), len(todo), "")
    return added
