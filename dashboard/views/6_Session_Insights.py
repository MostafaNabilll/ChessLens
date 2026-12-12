import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

MIN_SESSIONS = 5
LENGTHS = ["1 to 2", "3 to 5", "6 to 10", "11 to 20", "21 or more"]

user = st.session_state.player
df = data.table("gold_sessions", user, version=data.version(user))
if df.empty:
    ui.empty_state("Sessions only cover bullet, blitz and rapid, and you haven't played those yet.")

counts = df.groupby("time_class")["games_played"].sum()
choice = ui.time_class_picker(df["time_class"], key="session_tc", default=counts.idxmax())
df = df[df["time_class"] == choice].copy()
df["length"] = pd.cut(df["games_played"], bins=[0, 2, 5, 10, 20, float("inf")], labels=LENGTHS)

by = df.groupby("length", observed=False).agg(
    sessions=("session_id", "size"),
    rating=("rating_delta", "mean"),
    gained=("rating_delta", lambda d: (d > 0).mean()),
).reset_index()
solid = by[by["sessions"] >= MIN_SESSIONS]

question = "How many games should you play in one sitting?"
if len(solid) < 2:
    ui.answer(question, "Not enough sessions yet to compare lengths.",
              f"Each session length needs at least {MIN_SESSIONS} sessions.")
else:
    best = solid.loc[solid["rating"].idxmax()]
    worst = solid.loc[solid["rating"].idxmin()]
    if best["rating"] - worst["rating"] < 3:
        headline = "Session length doesn't change your results much."
    elif best["rating"] >= 1:
        headline = f"Your sweet spot is {best['length']} games. Those sessions gain you {ui.signed(best['rating'])} rating on average."
    else:
        headline = f"Stop after {best['length']} games. Longer sessions cost you more rating."
    detail = (f"{worst['length']}-game sessions are your worst, at {ui.signed(worst['rating'])}. "
              f"Based on {ui.plural(int(by['sessions'].sum()), 'session')} of {choice}.")
    ui.answer(question, headline, detail)

c1, c2, c3 = st.columns(3)
c1.metric("Sessions", f"{len(df):,}", border=True)
c2.metric("Games per session", f"{df['games_played'].mean():.1f}", help="Average", border=True)
c3.metric("Sessions that gained rating", ui.pct((df["rating_delta"] > 0).mean()), border=True)

ui.section("Average rating change by session length")
fig = go.Figure(go.Bar(
    x=by["length"].astype(str), y=by["rating"].fillna(0),
    marker_color=[ui.NEUTRAL if s < MIN_SESSIONS else (ui.WIN if r >= 0 else ui.LOSS)
                  for s, r in zip(by["sessions"], by["rating"].fillna(0))],
    text=[("" if s == 0 else f"{ui.signed(r)}<br><span style='font-size:11px'>{s:,} sessions</span>")
          for s, r in zip(by["sessions"], by["rating"].fillna(0))],
    textposition="outside", cliponaxis=False,
    hovertemplate="%{x} games: %{y:+.1f} rating on average<extra></extra>",
))
fig.add_hline(y=0, line_color="rgba(128,128,128,0.6)", line_width=1)
ui.style(fig, height=360, x_title="Games in the session")
fig.update_yaxes(rangemode="normal")
ui.show(fig)

with st.expander("How this is worked out"):
    st.write(
        "A session is a run of games in the same time control with less than 30 minutes between them. "
        "Rating change runs from your rating before the first game to your rating after the last one. "
        f"Lengths with fewer than {MIN_SESSIONS} sessions stay grey. Daily games aren't included."
    )
