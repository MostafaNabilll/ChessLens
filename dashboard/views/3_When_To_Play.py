import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

MIN_GAMES = 30  # a day-and-time slot needs this many games (or 2% of all games, if more) to be compared
MIN_SLOT_GAMES = 4
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
PARTS = ["morning", "afternoon", "evening", "night"]

user = st.session_state.player
df = data.table("gold_time_of_day", user, version=data.version(user))

choice = ui.time_class_picker(df["time_class"], key="when_tc", default="all", allow_all=True)
if choice != "all":
    df = df[df["time_class"] == choice]
if df.empty:
    ui.empty_state("No games in this time control yet.")

local = ui.to_local(df["end_at"])
df = df.assign(
    won=(df["result"] == "win").astype(float),
    hour=local.dt.hour,
    day=pd.Categorical(local.dt.day_name(), categories=DAYS, ordered=True),
    part=pd.cut(local.dt.hour, bins=[-1, 5, 11, 17, 23], labels=["night", "morning", "afternoon", "evening"]),
)
overall = df["won"].mean()

cells = df.groupby(["day", "part"], observed=False).agg(games=("won", "size"), win_rate=("won", "mean")).reset_index()
min_games = max(MIN_GAMES, round(0.02 * len(df)))
solid = cells[cells["games"] >= min_games]

question = "When do you play your best chess?"
if len(solid) < 2:
    ui.answer(question, "Not enough games yet to compare times of day.",
              f"A day and time slot needs at least {min_games} games before it's compared.")
else:
    best = solid.loc[solid["win_rate"].idxmax()]
    worst = solid.loc[solid["win_rate"].idxmin()]
    ui.answer(
        question,
        f"Your best time is {best['day']} {best['part']}, when you win {ui.pct(best['win_rate'])}. "
        f"Your worst is {worst['day']} {worst['part']}, at {ui.pct(worst['win_rate'])}.",
        f"Your overall win rate is {ui.pct(overall)}. Those two slots have {int(best['games']):,} and "
        f"{int(worst['games']):,} games; slots with fewer than {min_games} are left out.",
    )

ui.section("Your week, hour by hour")
mode = st.segmented_control("Colour by", ["games", "wins"], default="games", key="when_mode",
                            format_func={"games": "Games played", "wins": "Win rate"}.get,
                            label_visibility="collapsed") or "games"

by_slot = (df.groupby(["day", "hour"], observed=False)
           .agg(games=("won", "size"), wins=("won", "sum"),
                draws=("result", lambda r: (r == "draw").sum()), losses=("result", lambda r: (r == "loss").sum()))
           .reset_index())
games_grid = by_slot.pivot(index="day", columns="hour", values="games").reindex(index=DAYS, columns=range(24)).fillna(0)
wins_grid = by_slot.pivot(index="day", columns="hour", values="wins").reindex(index=DAYS, columns=range(24)).fillna(0)
draws_grid = by_slot.pivot(index="day", columns="hour", values="draws").reindex(index=DAYS, columns=range(24)).fillna(0)
loss_grid = by_slot.pivot(index="day", columns="hour", values="losses").reindex(index=DAYS, columns=range(24)).fillna(0)
rate_grid = (wins_grid / games_grid.replace(0, np.nan))

hover = np.empty(games_grid.shape, dtype=object)
for i, d in enumerate(DAYS):
    for h in range(24):
        n = int(games_grid.iat[i, h])
        slot = f"{d} {h:02d}:00 to {(h + 1) % 24:02d}:00"
        hover[i, h] = (f"{slot}<br>No games" if n == 0 else
                       f"{slot}<br>{n} game{'s' if n != 1 else ''}: {int(wins_grid.iat[i, h])} won, "
                       f"{int(draws_grid.iat[i, h])} drawn, {int(loss_grid.iat[i, h])} lost"
                       f"<br>Win rate {rate_grid.iat[i, h]:.0%}")

if mode == "games":
    levels, _ = ui.activity_levels(games_grid.to_numpy().ravel())
    fig = go.Figure(go.Heatmap(
        z=levels.reshape(games_grid.shape), x=list(range(24)), y=DAYS, text=hover,
        hovertemplate="%{text}<extra></extra>", colorscale=ui.level_scale(), zmin=0, zmax=4.999,
        showscale=False, xgap=3, ygap=3,
    ))
else:
    enough = games_grid >= MIN_SLOT_GAMES
    fig = go.Figure(go.Heatmap(
        z=np.where(enough, 0, np.nan), x=list(range(24)), y=DAYS, text=hover,
        hovertemplate="%{text}<extra></extra>", colorscale=[[0, ui.LEVEL_COLORS[0]], [1, ui.LEVEL_COLORS[0]]],
        showscale=False, xgap=3, ygap=3,
    ))
    fig.add_trace(go.Heatmap(
        z=rate_grid.where(enough).to_numpy(), x=list(range(24)), y=DAYS, text=hover,
        hovertemplate="%{text}<extra></extra>",
        colorscale=[[0, "#C4505C"], [0.5, "rgba(128,128,128,0.25)"], [1, "#4E7F59"]],
        zmid=overall, zmin=max(0, overall - 0.3), zmax=min(1, overall + 0.3),
        showscale=False, xgap=3, ygap=3,
    ))
    empty_slots = np.where(games_grid.to_numpy() < MIN_SLOT_GAMES, 0, np.nan)
    fig.add_trace(go.Heatmap(
        z=empty_slots, x=list(range(24)), y=DAYS, text=hover, hovertemplate="%{text}<extra></extra>",
        colorscale=[[0, "rgba(128,128,128,0.08)"], [1, "rgba(128,128,128,0.08)"]],
        showscale=False, xgap=3, ygap=3,
    ))

ui.square_cells(fig, rows=7, cols=24, cell=34)
fig.update_xaxes(tickvals=list(range(0, 24, 3)), ticktext=[f"{h:02d}:00" for h in range(0, 24, 3)], side="bottom")
fig.update_yaxes(ticktext=[d[:3] for d in DAYS], tickvals=DAYS)
ui.show(fig)

if mode == "games":
    ui.level_legend()
    busiest = by_slot.loc[by_slot["games"].idxmax()]
    ui.note(f"You play most on {busiest['day']}s around {int(busiest['hour']):02d}:00. "
            f"Times are in {ui.local_tz()}.")
else:
    st.markdown(
        '<p class="cl-note" style="text-align:right;max-width:none">Losing more '
        '<span style="display:inline-block;width:60px;height:11px;border-radius:2px;vertical-align:-1px;'
        'background:linear-gradient(90deg,#C4505C,rgba(128,128,128,0.25),#4E7F59)"></span> Winning more</p>',
        unsafe_allow_html=True,
    )
    ui.note(f"Faint squares have fewer than {MIN_SLOT_GAMES} games. Times are in {ui.local_tz()}.")
