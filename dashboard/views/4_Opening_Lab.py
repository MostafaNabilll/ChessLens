import plotly.graph_objects as go
import streamlit as st

import data
import ui

MIN_GAMES = 10

user = st.session_state.player
version = data.version(user)
summary = data.table("gold_opening_summary", user, version)
trends = data.table("gold_opening_trends", user, version)

counts = summary.groupby("time_class")["games_played"].sum()
choice = ui.time_class_picker(summary["time_class"], key="opening_tc", default=counts.idxmax() if len(counts) else None)
color = st.segmented_control("Colour", ["white", "black"], default="white", key="opening_color",
                             format_func=lambda c: f"With {c}", label_visibility="collapsed") or "white"
s = summary[(summary["time_class"] == choice) & (summary["player_color"] == color)
            & (summary["opening_family"] != "Unknown")]
s = s.sort_values("games_played", ascending=False)
solid = s[s["games_played"] >= MIN_GAMES]

question = f"Which openings are working for you with {color}?"
if len(solid) < 2:
    ui.answer(question, "Not enough games per opening yet to compare them.",
              f"An opening needs {MIN_GAMES} games with {color} in this time control before it's compared.")
else:
    best = solid.loc[solid["win_rate"].idxmax()]
    worst = solid.loc[solid["win_rate"].idxmin()]
    top = solid.iloc[0]
    ui.answer(
        question,
        f"You do best in the {best['opening_family']}, winning {ui.pct(best['win_rate'])}, "
        f"and worst in the {worst['opening_family']}, at {ui.pct(worst['win_rate'])}.",
        f"Your most common opening with {color} is the {top['opening_family']} "
        f"({ui.plural(int(top['games_played']), 'game')}). Out of {ui.plural(len(solid), 'opening')} "
        f"reached at least {MIN_GAMES} times. Opening names describe both players' moves, "
        f"so some of these are your opponent's choice.",
    )

ui.section("All openings")
latest_trend = (trends[(trends["time_class"] == choice) & (trends["player_color"] == color)].sort_values("month")
                .groupby("opening_family").tail(1).set_index("opening_family")["trend"])
table = s.assign(
    trend=s["opening_family"].map(latest_trend).fillna("").str.replace("new", "").str.capitalize(),
    record=s["wins"].astype(int).astype(str) + " / " + s["draws"].astype(int).astype(str)
    + " / " + s["losses"].astype(int).astype(str),
    win_pct=s["win_rate"] * 100,
)[["opening_family", "games_played", "record", "win_pct", "avg_opponent_rating", "trend", "last_played_at"]]
table["last_played_at"] = ui.to_local(table["last_played_at"])
st.dataframe(
    table, hide_index=True, width="stretch", height=min(35 * (len(table) + 1) + 3, 460),
    column_config={
        "opening_family": st.column_config.TextColumn("Opening", width="medium"),
        "games_played": st.column_config.NumberColumn("Games"),
        "record": st.column_config.TextColumn("Won / drawn / lost"),
        "win_pct": st.column_config.ProgressColumn("Win rate", format="%.0f%%", min_value=0, max_value=100),
        "avg_opponent_rating": st.column_config.NumberColumn("Avg opponent", format="%d"),
        "trend": st.column_config.TextColumn("Last month", help="Compared with the previous month with 5+ games"),
        "last_played_at": st.column_config.DateColumn("Last played", format="D MMM YYYY"),
    },
)

ui.section("Month by month", "Months with at least 5 games of the opening.")
t = trends[(trends["time_class"] == choice) & (trends["player_color"] == color)
           & (trends["opening_family"] != "Unknown")]
options = [o for o in s["opening_family"] if o in set(t["opening_family"])]
if not options:
    ui.note("No opening has reached 5 games in a single month yet.")
else:
    picked = st.multiselect("Openings to compare", options, default=options[:3], label_visibility="collapsed",
                            placeholder="Pick openings to compare")
    fig = go.Figure()
    for opening in picked:
        o = t[t["opening_family"] == opening].sort_values("month")
        fig.add_trace(go.Scatter(
            x=o["month"], y=o["win_rate"], mode="lines+markers", name=opening, customdata=o["games_played"],
            hovertemplate=f"{ui.esc(opening)}<br>%{{x|%B %Y}}: %{{y:.0%}} over %{{customdata}} games<extra></extra>",
        ))
    ui.style(fig, height=360, y_pct=True)
    fig.update_layout(showlegend=True, legend=dict(orientation="h", y=-0.15))
    fig.update_yaxes(range=[0, 1])
    fig.update_xaxes(tickformat="%b %Y", dtick="M1")
    ui.show(fig)
