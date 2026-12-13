import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

user = st.session_state.player
version = data.version(user)

games = data.games(user, version)
tc = data.table("gold_time_control_comparison", user, version)
tc = tc.set_index("time_class").loc[ui.order_time_classes(tc["time_class"])].reset_index()

total = len(games)
win_rate = (games["result"] == "win").mean()
first, last = ui.to_local(games["end_at"]).iloc[[0, -1]]
span = f"{first:%B %Y}" if (first.year, first.month) == (last.year, last.month) else f"{first:%B %Y} to {last:%B %Y}"

solid = tc[tc["total_games"] >= 30]
if len(solid) >= 2:
    best = solid.loc[solid["win_rate"].idxmax()]
    headline = f"{ui.plural(total, 'game')}, and {best['time_class']} is where you win most often."
    detail = (f"Played {span}. You win {ui.pct(best['win_rate'])} of {best['time_class']} games, "
              f"against {ui.pct(win_rate)} overall.")
else:
    headline = f"{ui.plural(total, 'game')}, {ui.pct(win_rate)} of them won."
    detail = f"Played {span}."

ui.answer(f"How is {user} doing?", headline, detail)

# Ratings per time control, with the last 60 games as a sparkline
cols = st.columns(len(tc))
for col, row in zip(cols, tc.itertuples()):
    with col:
        gap = int(row.current_rating - row.peak_rating)
        recent = games.loc[games["time_class"] == row.time_class, "player_rating"].tail(60).tolist()
        st.metric(
            f"{row.time_class.title()} rating",
            f"{int(row.current_rating):,}",
            delta="At its peak" if gap >= 0 else f"Peak {int(row.peak_rating):,}",
            delta_color="off", delta_arrow="off", border=True,
            chart_data=recent if len(recent) > 2 else None, chart_type="line",
        )
        ui.result_strip(row.win_rate, row.draw_rate, row.loss_rate, label=ui.plural(row.total_games, "game"))

ui.section("Rating over time")
choice = ui.time_class_picker(tc["time_class"], key="overview_tc",
                              default=tc.loc[tc["total_games"].idxmax(), "time_class"])
g = games[games["time_class"] == choice].copy()
if len(g) < 2:
    ui.note("Not enough games in this time control to draw a line yet.")
else:
    g["when"] = ui.to_local(g["end_at"])
    fig = go.Figure(go.Scatter(
        x=g["when"], y=g["player_rating"], mode="lines", line=dict(color=ui.WIN, width=1.75),
        hovertemplate="%{x|%d %b %Y, %H:%M}<br>Rating %{y}<extra></extra>",
    ))
    peak = g.loc[g["player_rating"].idxmax()]
    span = (g["when"].max() - g["when"].min()) or 1
    where = (peak["when"] - g["when"].min()) / span
    peak_pos = "top right" if where < 0.15 else "top left" if where > 0.85 else "top center"
    fig.add_trace(go.Scatter(x=[peak["when"]], y=[peak["player_rating"]], mode="markers+text",
                             marker=dict(color=ui.WIN, size=7), text=[f"Peak {peak['player_rating']}"],
                             textposition=peak_pos, hoverinfo="skip", cliponaxis=False))
    ui.style(fig, height=340)
    fig.update_yaxes(rangemode="normal")
    ui.show(fig)

ui.section("Patterns across all games")


def longest_run(results: pd.Series, value: str) -> int:
    best = run = 0
    for r in results:
        run = run + 1 if r == value else 0
        best = max(best, run)
    return best


white = games[games["player_color"] == "white"]
black = games[games["player_color"] == "black"]
c1, c2 = st.columns(2)
c1.metric("Longest winning run", ui.plural(longest_run(games["result"], "win"), "game"), border=True)
c2.metric("Longest losing run", ui.plural(longest_run(games["result"], "loss"), "game"), border=True)
c3, c4 = st.columns(2)
for col, side, name in ((c3, white, "white"), (c4, black, "black")):
    counts = side["result"].value_counts()
    wins, draws, losses = counts.get("win", 0), counts.get("draw", 0), counts.get("loss", 0)
    with col:
        st.metric(f"With {name}", f"{ui.wdl_pct(wins, draws, losses)[0]}% won", border=True)
        ui.result_strip(wins, draws, losses, label=ui.plural(len(side), "game"))

timed = tc[tc["time_class"] != "daily"]
if not timed.empty:
    worst_clock = timed.loc[timed["timeout_loss_rate"].idxmax()]
    if worst_clock["timeout_loss_rate"] >= 0.1:
        ui.section("The clock",
                   f"You lose {ui.pct(worst_clock['timeout_loss_rate'])} of your {worst_clock['time_class']} games "
                   f"on time. That's about one game in {round(1 / worst_clock['timeout_loss_rate'])}.")
    else:
        ui.section("The clock", "Running out of time isn't a big problem for you in any time control.")
    fig = go.Figure(go.Bar(
        x=[t.title() for t in timed["time_class"]], y=timed["timeout_loss_rate"],
        marker_color=[ui.LOSS if r == timed["timeout_loss_rate"].max() and r >= 0.1 else ui.NEUTRAL
                      for r in timed["timeout_loss_rate"]],
        text=[ui.pct(r) for r in timed["timeout_loss_rate"]], textposition="outside", cliponaxis=False,
        hovertemplate="%{x}: %{y:.1%} of games lost on time<extra></extra>",
    ))
    ui.style(fig, height=260, y_pct=True)
    ui.show(fig)
