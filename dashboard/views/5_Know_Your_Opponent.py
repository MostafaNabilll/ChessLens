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
similar = df.loc[df.index.isin(["equal"])]


def weighted(frame, col):
    n = frame["games_played"].sum()
    return (frame[col] * frame["games_played"]).sum() / n if n else float("nan")


question = "How do you do against stronger and weaker players?"
if stronger["games_played"].sum() < MIN_GAMES or weaker["games_played"].sum() < MIN_GAMES:
    ui.answer(question, "Not enough games against stronger and weaker players yet.",
              f"Each side needs at least {MIN_GAMES} games in this time control.")
else:
    up, down = weighted(stronger, "win_rate"), weighted(weaker, "win_rate")
    headline = (f"You win {ui.pct(down)} of games against lower-rated players "
                f"and {ui.pct(up)} against higher-rated ones.")
    detail = ""
    if not similar.empty and similar["games_played"].sum() >= MIN_GAMES:
        detail = f"Against players within 50 points of you, you win {ui.pct(weighted(similar, 'win_rate'))}. "
    detail += (f"Based on {ui.plural(int(df['games_played'].sum()), 'game')} of {choice}, using both ratings "
               "at the time of each game.")
    ui.answer(question, headline, detail)

ui.section("Results by opponent rating", "Tap a bar to see the exact numbers.")
labels = [BUCKETS[b] for b in df.index]
fig = go.Figure()
for col, name, colour in (("win_rate", "Won", ui.WIN), ("draw_rate", "Drawn", ui.DRAW), ("loss_rate", "Lost", ui.LOSS)):
    fig.add_trace(go.Bar(
        x=labels, y=df[col], name=name, marker_color=colour,
        text=[ui.pct(v) if col == "win_rate" and v >= 0.08 else "" for v in df[col]],
        textposition="inside", insidetextanchor="end", textfont=dict(color="white", size=13),
        customdata=df["games_played"],
        hovertemplate=f"{name}: %{{y:.0%}}<extra>%{{customdata:,}} games</extra>",
    ))
fig.add_trace(go.Scatter(
    x=labels, y=[1.0] * len(labels), mode="text", text=[f"{int(g):,} games" for g in df["games_played"]],
    textposition="top center", hoverinfo="skip", showlegend=False, cliponaxis=False,
    textfont=dict(size=11, color="rgba(128,128,128,1)"),
))
ui.style(fig, height=380, y_pct=True, x_title="Opponent's rating compared with yours")
fig.update_layout(barmode="stack", showlegend=True, legend=dict(orientation="h", y=1.16, x=0, traceorder="normal"), bargap=0.3)
fig.update_yaxes(range=[0, 1.1], tickvals=[0, 0.25, 0.5, 0.75, 1])
ui.show(fig)

c1, c2 = st.columns(2)
higher_wins = int(df["wins_vs_higher_rated"].sum())
c1.metric("Wins against higher-rated players", f"{higher_wins:,}", border=True)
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
