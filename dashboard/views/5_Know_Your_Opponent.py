import plotly.graph_objects as go
import streamlit as st

import data
import ui

MIN_GAMES = 10
BUCKETS = {
    "much_lower": "200+ below you",
    "lower": "50 to 200 below",
    "equal": "Within 50",
    "higher": "50 to 200 above",
    "much_higher": "200+ above you",
}

user = st.session_state.player
version = data.version(user)
df = data.table("gold_opponent_analysis", user, version)

counts = df.groupby("time_class")["games_played"].sum()
choice = ui.time_class_picker(df["time_class"], key="opp_tc", default=counts.idxmax() if len(counts) else None)
df = df[df["time_class"] == choice].set_index("rating_bucket").reindex(list(BUCKETS)).dropna(subset=["games_played"])

stronger = df.loc[df.index.isin(["higher", "much_higher"])]
weaker = df.loc[df.index.isin(["lower", "much_lower"])]


def weighted(frame, col):
    return (frame[col] * frame["games_played"]).sum() / frame["games_played"].sum()


question = "How do you do against stronger and weaker players?"
if stronger["games_played"].sum() < MIN_GAMES or weaker["games_played"].sum() < MIN_GAMES:
    ui.answer(question, "Not enough games against stronger and weaker players yet.",
              f"Each side needs at least {MIN_GAMES} games in this time control.")
else:
    up_gap = weighted(stronger, "score") - weighted(stronger, "expected_score")
    down_gap = weighted(weaker, "score") - weighted(weaker, "expected_score")
    if up_gap >= 0.03 and down_gap <= -0.03:
        headline = "You punch above your rating against stronger players but drop points to weaker ones."
    elif up_gap >= 0.03:
        headline = "You beat your rating's expectations against stronger players."
    elif down_gap <= -0.03:
        headline = "You drop more points than you should against lower-rated players."
    elif up_gap <= -0.03:
        headline = "Stronger players beat you more often than the rating gap predicts."
    else:
        headline = "You score about what your rating predicts, whoever you play."
    ui.answer(
        question, headline,
        f"Against stronger players you score {ui.pct(weighted(stronger, 'score'))} where the rating gap "
        f"predicts {ui.pct(weighted(stronger, 'expected_score'))}. Against weaker players, "
        f"{ui.pct(weighted(weaker, 'score'))} against {ui.pct(weighted(weaker, 'expected_score'))} expected.",
    )

ui.section("Your score against the rating prediction",
           "Score counts a win as 1 and a draw as half. The dash marks what the rating gap predicts.")
labels = [BUCKETS[b] for b in df.index]
colours = [ui.NEUTRAL if g < MIN_GAMES else (ui.WIN if s >= e else ui.LOSS)
           for g, s, e in zip(df["games_played"], df["score"], df["expected_score"])]
fig = go.Figure()
fig.add_trace(go.Bar(
    x=labels, y=df["score"], marker_color=colours,
    text=[f"{ui.pct(s)}<br><span style='font-size:11px'>{int(g):,} games</span>" for s, g in zip(df["score"], df["games_played"])],
    textposition="outside", cliponaxis=False,
    hovertemplate="Opponents %{x}<br>You scored %{y:.0%}<extra></extra>",
))
fig.add_trace(go.Scatter(
    x=labels, y=df["expected_score"], mode="markers",
    marker=dict(symbol="line-ew", size=46, line=dict(width=2.5, color="rgba(128,128,128,0.95)")),
    hovertemplate="Rating gap predicts %{y:.0%}<extra></extra>",
))
ui.style(fig, height=380, y_pct=True, x_title="Opponent's rating compared with yours")
fig.update_yaxes(range=[0, 1.1])
ui.show(fig)

c1, c2 = st.columns(2)
c1.metric("Upset wins", f"{int(df['upset_wins'].sum()):,}", help="Wins the rating gap said you'd probably lose",
          border=True)
c2.metric("Average opponent", f"{weighted(df, 'avg_opponent_rating'):,.0f}", border=True)

ui.section("Players you've faced most")
games = data.games(user, version)
g = games[games["time_class"] == choice]
rivals = (g.groupby("opponent_username")
          .agg(games=("result", "size"), won=("result", lambda r: (r == "win").sum()),
               drawn=("result", lambda r: (r == "draw").sum()), lost=("result", lambda r: (r == "loss").sum()),
               last=("end_at", "max"))
          .query("games >= 2").sort_values(["games", "last"], ascending=False).head(10).reset_index())
if rivals.empty:
    ui.note("You haven't played anyone more than once in this time control.")
else:
    rivals["last"] = ui.to_local(rivals["last"])
    rivals["profile"] = "https://www.chess.com/member/" + rivals["opponent_username"].str.lower()
    st.dataframe(
        rivals[["opponent_username", "games", "won", "drawn", "lost", "last", "profile"]],
        hide_index=True, width="stretch",
        column_config={
            "opponent_username": st.column_config.TextColumn("Opponent"),
            "games": st.column_config.NumberColumn("Games"),
            "won": st.column_config.NumberColumn("Won"),
            "drawn": st.column_config.NumberColumn("Drawn"),
            "lost": st.column_config.NumberColumn("Lost"),
            "last": st.column_config.DateColumn("Last game", format="D MMM YYYY"),
            "profile": st.column_config.LinkColumn("Profile", display_text="View"),
        },
    )
