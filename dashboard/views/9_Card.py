import pandas as pd
import streamlit as st

import data
import ui
from chesslens.card import MIN_GAMES, card_stats, period_for
from chesslens.card_render import APP_URL, render

user = st.session_state.player
version = data.version(user)
today = pd.Timestamp.now(tz=ui.local_tz()).tz_localize(None).normalize()


@st.cache_data(ttl=data.TTL, show_spinner=False)
def build(username: str, version: str, tz: str, day: str):
    games = data.games(username, version).copy()
    games["when"] = ui.to_local(games["end_at"])
    stats = card_stats(games, pd.Timestamp(day))
    if stats is None:
        period = period_for(pd.Timestamp(day))
        in_period = games["when"].dt.normalize().between(period.start, period.end).sum()
        return None, None, int(in_period), period.label
    return stats, render(stats, username), stats.games, stats.period.label


stats, png, n_games, label = build(user, version, ui.local_tz(), str(today.date()))

if stats is None:
    missing = MIN_GAMES - n_games
    ui.answer("Your card", f"Play {ui.plural(missing, 'more game')} to unlock it.",
              f"The card needs at least {MIN_GAMES} games in the period ({label.removeprefix('My ').removesuffix(' in chess')}).")
    st.stop()

title = f"The {stats.nickname} {stats.piece}"
ui.answer("Your card", f"You're {title}.",
          f"{stats.main_class.title()} is {ui.pct(stats.main_share)} of your games, "
          f"and you played on {stats.days_played:,} of {stats.days_possible:,} days.")

left, right = st.columns([3, 2], gap="large")
with left:
    st.image(png, width="stretch")
with right:
    period = stats.period.label.removeprefix("My ").removesuffix(" in chess").replace(" ", "-").lower()
    st.download_button("Download card", png, file_name=f"chesslens-{user}-{period}.png", mime="image/png",
                       type="primary", icon=":material/download:", width="stretch")
    ui.section("Caption for your post")
    st.code(f"I'm {title}. What's your piece? https://{APP_URL}", language=None, wrap_lines=True)
    ui.note("Your card updates with every new game until the period ends.")
