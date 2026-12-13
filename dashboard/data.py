"""Cached reads. `version` changes whenever a player's games are updated, which refreshes the cache."""
import pandas as pd
import streamlit as st

from chesslens import db, pipeline

TTL = 1800


@st.cache_data(ttl=TTL, show_spinner=False)
def table(name: str, username: str, version: str) -> pd.DataFrame:
    return db.query(f"SELECT * FROM main_gold.{name} WHERE username = ?", [username])


@st.cache_data(ttl=TTL, show_spinner=False)
def games(username: str, version: str) -> pd.DataFrame:
    """Every game for a player without the heavy PGN column."""
    return db.query("""
        SELECT game_id, game_url, end_at, time_control, time_class, player_color, player_rating,
               opponent_rating, opponent_username, rating_diff, result, result_type,
               opponent_result_type, opening_name, opening_family
        FROM main_silver.silver_games
        WHERE username = ?
        ORDER BY end_at
    """, [username])


@st.cache_data(ttl=TTL, show_spinner=False)
def pgn(username: str, game_id: str) -> str:
    df = db.query("SELECT pgn FROM main_silver.silver_games WHERE username = ? AND game_id = ?",
                  [username, game_id])
    return "" if df.empty else (df["pgn"].iloc[0] or "")


@st.cache_data(ttl=20, show_spinner=False)
def status(username: str) -> dict:
    """How many games we hold for a player and when they were last updated."""
    try:
        n = db.query("SELECT count(*) AS n FROM main_silver.silver_games WHERE username = ?", [username])["n"].iloc[0]
    except Exception:
        n = 0
    try:
        t = db.query("SELECT max(last_synced_at) AS t FROM players WHERE username = ?", [username])["t"].iloc[0]
    except Exception:
        t = None
    try:  # the capped column only exists once a sync has run on the new code
        c = db.query("SELECT bool_or(capped) AS c FROM players WHERE username = ?", [username])["c"].iloc[0]
        capped = bool(c) if not pd.isna(c) else False
    except Exception:
        capped = False
    return {"games": int(n), "synced_at": None if pd.isna(t) else pd.Timestamp(t), "capped": capped}


def version(username: str) -> str:
    s = st.session_state.get("player_status") or status(username)
    # The models hash makes cached tables expire when a deploy changes a model's columns
    return f"{s['games']}-{s['synced_at']}-{pipeline.models_hash()}"
