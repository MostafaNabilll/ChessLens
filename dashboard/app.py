import base64
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

import pandas as pd
import streamlit as st

st.set_page_config(page_title="ChessLens", page_icon=":material/chess:", layout="wide",
                   initial_sidebar_state="collapsed")


def load_secrets_into_env():
    """Streamlit secrets -> env vars, so dbt (a subprocess) sees the same database."""
    try:
        for key in ("CHESSLENS_DB_PATH", "MOTHERDUCK_TOKEN"):
            if key in st.secrets and not os.getenv(key):
                os.environ[key] = str(st.secrets[key])
    except Exception:
        pass  # no secrets file: local development with the DuckDB file


load_secrets_into_env()

from chesslens import card, card_render, ingest, pipeline  # noqa: E402
import data  # noqa: E402
import ui  # noqa: E402

SAMPLE_PLAYER = "maxime-ana"
GITHUB_URL = "https://github.com/MostafaNabilll/ChessLens"
ARTICLE_URL = "https://medium.com/@mostafaanany/i-played-1-379-chess-games-in-3-months-the-data-explains-why-i-keep-losing-6134fbfac003"
AUTO_REFRESH_HOURS = float(os.getenv("CHESSLENS_AUTO_REFRESH_HOURS", "12"))
MANUAL_REFRESH_MINUTES = 5

ui.inject_css()


@st.cache_resource
def prepare_database(models_hash: str):
    """Runs once per process and again whenever a deploy changes a model, even without a restart."""
    ingest.ensure_tables()
    pipeline.ensure_models()
    return True


prepare_database(pipeline.models_hash())


# ---------------------------------------------------------------- who are we looking at

def set_player(username):
    st.session_state.player = username
    st.session_state.pop("player_status", None)
    if username:
        st.query_params["user"] = username
    else:
        st.query_params.clear()


def current_player():
    from_url = ingest.normalize(st.query_params.get("user", ""))
    if from_url and ingest.is_valid_username(from_url):
        st.session_state.player = from_url
    player = st.session_state.get("player")
    if player:
        st.query_params["user"] = player  # page switches drop query params, so put it back
    return player


# ---------------------------------------------------------------- screens

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def sample_card(username: str, day: str) -> bytes | None:
    """The sample player's year card for the welcome screen. Refreshed a few times a day."""
    try:
        games = data.games(username, f"sample-{day}").copy()
        if games.empty:
            return None
        games["when"] = pd.to_datetime(games["end_at"], utc=True).dt.tz_convert("Europe/Paris").dt.tz_localize(None)
        stats = card.card_stats(games, pd.Timestamp(day))
        return card_render.render(stats, username) if stats else None
    except Exception:
        return None


def landing():
    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        st.markdown('<p class="cl-hero">Find out what your chess.com games say about how you play.</p>',
                    unsafe_allow_html=True)
        ui.note("ChessLens downloads every public game for a username and shows when you play best, "
                "whether losing streaks get to you, which openings work, and where each game turned.")
        st.write("")
        with st.form("player_form", border=False):
            c1, c2 = st.columns([3, 1.3], vertical_alignment="bottom")
            name = c1.text_input("Chess.com username", placeholder="e.g. hikaru")
            submitted = c2.form_submit_button("Analyze games", type="primary", width="stretch")
        if submitted:
            username = ingest.normalize(name)
            if not ingest.is_valid_username(username):
                st.error("Usernames are 3 to 25 letters, numbers, dashes or underscores.")
            else:
                try:
                    exists = ingest.player_exists(username)
                except Exception:
                    st.error("chess.com isn't responding right now. Try again in a minute.")
                    return
                if not exists:
                    st.error(f"chess.com has no player called {username}. Check the spelling.")
                else:
                    set_player(username)
                    st.rerun()
        st.write("")
        if st.button(f"Or look at a sample player ({SAMPLE_PLAYER})", type="tertiary"):
            set_player(SAMPLE_PLAYER)
            st.rerun()
    with right:
        png = sample_card(SAMPLE_PLAYER, str(pd.Timestamp.now().date()))
        if png:
            b64 = base64.b64encode(png).decode()
            st.html(f'<div class="cl-sample"><img src="data:image/png;base64,{b64}" '
                    f'alt="Sample year card for {ui.esc(SAMPLE_PLAYER)}"></div>')


def progress_screen(username):
    st.markdown(f'<p class="cl-hero">Getting {ui.esc(username)}\'s games.</p>', unsafe_allow_html=True)
    ui.note("You can close this page and come back later.")

    @st.fragment(run_every=2)
    def poll():
        job = pipeline.get_job(username)
        if job is None or not job.running:
            data.status.clear()
            st.rerun(scope="app")
        if job.state == "queued":
            st.progress(0.0, text="Waiting for other downloads to finish")
        elif job.state == "downloading":
            frac = job.done / job.total if job.total else 0.0
            text = job.label + (f" ({job.done + 1} of {job.total} months)" if job.total else "")
            st.progress(min(frac, 1.0), text=text)
        else:
            st.progress(1.0, text="Building your stats")

    poll()
    if st.button("Choose a different player", type="tertiary"):
        set_player(None)
        st.rerun()


def error_screen(username, job):
    st.markdown(f'<p class="cl-hero">Couldn\'t load {ui.esc(username)}.</p>', unsafe_allow_html=True)
    st.write(job.error if "chess.com has no player" in job.error
             else "Something went wrong while downloading or processing the games.")
    if "chess.com has no player" not in job.error:
        with st.expander("Technical details"):
            st.code(job.error)
    c1, c2, _ = st.columns([1, 1, 3])
    if c1.button("Try again", type="primary", width="stretch"):
        pipeline.start_sync(username)
        st.rerun()
    if c2.button("Choose a different player", width="stretch"):
        set_player(None)
        st.rerun()


def no_games_screen(username):
    st.markdown(f'<p class="cl-hero">{ui.esc(username)} has no standard chess games yet.</p>',
                unsafe_allow_html=True)
    ui.note("Only standard chess counts, not variants like Chess960.")
    if st.button("Choose a different player"):
        set_player(None)
        st.rerun()


def humanize_age(ts) -> str:
    if ts is None:
        return "never"
    minutes = (pd.Timestamp.now() - ts).total_seconds() / 60
    if minutes < 2:
        return "just now"
    if minutes < 60:
        return f"{minutes:.0f} minutes ago"
    if minutes < 48 * 60:
        return f"{minutes / 60:.0f} hours ago"
    return f"{minutes / 1440:.0f} days ago"


def sidebar(username, status):
    sb = st.sidebar
    sb.markdown('<p class="cl-wordmark">ChessLens</p>', unsafe_allow_html=True)
    sb.caption(f"{status['games']:,} games, updated {humanize_age(status['synced_at'])}")
    sb.divider()
    sb.caption(f"[Source code]({GITHUB_URL})  \n[How it was built]({ARTICLE_URL})")


def user_menu(username, status):
    """The username chip at the top right. Clicking it opens the player's actions."""
    initials = ui.initials(username).replace("\\", "").replace('"', "")
    st.html(f'<style>.st-key-cl-userchip button::before {{ content: "{initials}"; }}</style>')
    with st.container(key="cl-userchip"):
        with st.popover(username):
            st.markdown(f'<p class="cl-player">{ui.esc(username)}</p>', unsafe_allow_html=True)
            st.caption(f"{status['games']:,} games, updated {humanize_age(status['synced_at'])}")
            if status.get("capped"):
                st.caption("This player has a very long history, so only their most recent games are loaded.")

            job = pipeline.get_job(username)
            if job and job.running:
                st.caption("Checking chess.com for new games…")
            else:
                if job and job.state == "error":
                    st.caption("The last update failed. Your existing games are still here.")
                    if job.error:
                        st.caption(f"Reason: {job.error[:300]}")
                recent = status["synced_at"] is not None and \
                    (pd.Timestamp.now() - status["synced_at"]).total_seconds() < MANUAL_REFRESH_MINUTES * 60
                if st.button("Check for new games", width="stretch", disabled=recent,
                             help="Updated in the last few minutes" if recent else None):
                    pipeline.start_sync(username)
                    st.rerun()

            if st.button("Change player", width="stretch"):
                set_player(None)
                st.rerun()
            st.markdown(f"[Profile on chess.com](https://www.chess.com/member/{username})")


# ---------------------------------------------------------------- routing

player = current_player()

if not player:
    st.navigation([st.Page(landing, title="ChessLens", url_path="start")], position="hidden").run()
    st.stop()

job = pipeline.get_job(player)
status = data.status(player)

if job and job.running and status["games"] == 0:
    st.navigation([st.Page(lambda: progress_screen(player), title="ChessLens", url_path="loading")],
                  position="hidden").run()
    st.stop()

if status["games"] == 0:
    if job and job.state == "error":
        st.navigation([st.Page(lambda: error_screen(player, job), title="ChessLens", url_path="error")],
                      position="hidden").run()
    elif job and job.state == "done":
        st.navigation([st.Page(lambda: no_games_screen(player), title="ChessLens", url_path="empty")],
                      position="hidden").run()
    else:
        pipeline.start_sync(player)
        st.rerun()
    st.stop()

# Returning player with stale data: refresh in the background, keep showing what we have
if status["synced_at"] is not None and not (job and job.running):
    age_hours = (pd.Timestamp.now() - status["synced_at"]).total_seconds() / 3600
    if age_hours > AUTO_REFRESH_HOURS and not (job and job.state == "error"):
        job = pipeline.start_sync(player)

if job and job.state == "done" and st.session_state.get("seen_job") != (player, job.updated):
    st.session_state.seen_job = (player, job.updated)
    data.status.clear()
    status = data.status(player)
    if job.added:
        st.toast(f"Added {ui.plural(job.added, 'new game')}.")

st.session_state.player_status = status
sidebar(player, status)
user_menu(player, status)

if job and job.running:
    @st.fragment(run_every=5)
    def watch_background_sync():
        j = pipeline.get_job(player)
        if j is None or not j.running:
            st.rerun(scope="app")
    with st.sidebar:
        watch_background_sync()

pages = [
    st.Page("views/1_Overview.py", title="Overview", icon=":material/dashboard:", default=True),
    st.Page("views/9_Card.py", title="My card", icon=":material/style:", url_path="card"),
    st.Page("views/8_Activity.py", title="Activity", icon=":material/calendar_month:", url_path="activity"),
    st.Page("views/2_Tilt_Tracker.py", title="Losing streaks", icon=":material/trending_down:", url_path="streaks"),
    st.Page("views/3_When_To_Play.py", title="When to play", icon=":material/schedule:", url_path="when"),
    st.Page("views/4_Opening_Lab.py", title="Openings", icon=":material/menu_book:", url_path="openings"),
    st.Page("views/5_Know_Your_Opponent.py", title="Opponents", icon=":material/groups:", url_path="opponents"),
    st.Page("views/6_Session_Insights.py", title="Sessions", icon=":material/timer:", url_path="sessions"),
    st.Page("views/7_Game_Replay.py", title="Game review", icon=":material/chess:", url_path="review"),
]
st.navigation(pages, position="top").run()
