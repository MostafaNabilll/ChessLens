import plotly.graph_objects as go
import streamlit as st

import data
import ui

MIN_TILTED = 20

user = st.session_state.player
df = data.table("gold_tilt_analysis", user, version=data.version(user))

choice = ui.time_class_picker(df["time_class"], key="tilt_tc", default="all", allow_all=True)
if choice != "all":
    df = df[df["time_class"] == choice]

df = df.assign(won=(df["result"] == "win").astype(float))
normal = df.loc[~df["is_tilted"], "won"]
tilted = df.loc[df["is_tilted"], "won"]

question = "Does losing make you lose more?"
if len(tilted) < MIN_TILTED:
    ui.answer(question, "Not enough losing streaks yet to tell.",
              f"You've started {ui.plural(len(tilted), 'game')} right after three losses in a row. "
              f"Come back after about {MIN_TILTED}.")
else:
    n, t = normal.mean(), tilted.mean()
    if t <= n - 0.05:
        headline = f"Yes. After three losses in a row, your win rate drops from {ui.pct(n)} to {ui.pct(t)}."
        detail = "That's a good moment to take a break instead of queueing another game."
    elif t >= n + 0.05:
        headline = f"No. You actually win more after three losses in a row: {ui.pct(t)}, against {ui.pct(n)} normally."
        detail = "Losing streaks seem to sharpen your focus rather than rattle you."
    else:
        headline = f"Not really. After three losses in a row you still win {ui.pct(t)}, close to your usual {ui.pct(n)}."
        detail = "Losing streaks don't seem to change how you play."
    ui.answer(question, headline, detail + f" Based on {ui.plural(len(tilted), 'game')} played after a streak.")

ui.section("Win rate by how many losses came right before",
           "The dotted line is your usual win rate. Bars from three losses on are coloured when they "
           "have at least 5 games.")
df = df.assign(streak=df["consecutive_losses_before"].clip(upper=5))
by = df.groupby("streak").agg(games=("won", "size"), win_rate=("won", "mean")).reset_index()
labels = {0: "No loss", 1: "1", 2: "2", 3: "3", 4: "4", 5: "5 or more"}
baseline = normal.mean() if len(normal) else df["won"].mean()


def colour(row):
    if row.streak < 3 or row.games < 5:
        return ui.NEUTRAL
    return ui.WIN if row.win_rate >= baseline else ui.LOSS


fig = go.Figure(go.Bar(
    x=[labels[s] for s in by["streak"]], y=by["win_rate"],
    marker_color=[colour(r) for r in by.itertuples()],
    text=[f"{ui.pct(w)}<br><span style='font-size:11px'>{g:,} games</span>" for w, g in zip(by["win_rate"], by["games"])],
    textposition="outside", cliponaxis=False,
    hovertemplate="%{x} losses before: %{y:.0%} won<extra></extra>",
))
ui.reference_line(fig, baseline, f"Your usual win rate, {ui.pct(baseline)}")
ui.style(fig, height=380, y_pct=True, x_title="Losses in a row before the game")
fig.update_xaxes(type="category")
fig.update_yaxes(range=[0, 1.05])
ui.show(fig)

with st.expander("How this is worked out"):
    st.write(
        "Every game is matched with the number of games you lost in a row right before it. "
        "A streak only carries over if the previous game ended less than an hour earlier, so losses "
        "from yesterday don't count against today's first game. Games after three or more straight "
        "losses are compared with all your other games. Bars with fewer than 5 games stay grey "
        "because they're too small to read anything into."
    )
