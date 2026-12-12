import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

user = st.session_state.player
games = data.games(user, data.version(user)).copy()
games["when"] = ui.to_local(games["end_at"])
games["day"] = games["when"].dt.normalize()

today = pd.Timestamp.now(tz=ui.local_tz()).tz_localize(None).normalize()
first_day = games["day"].min()
span_days = (today - first_day).days + 1
per_day = games.groupby("day").size()
active_days = len(per_day)


def longest_daily_streak(days: pd.Series) -> int:
    d = pd.Series(sorted(days.unique()))
    if d.empty:
        return 0
    breaks = d.diff().dt.days.ne(1).cumsum()
    return int(breaks.value_counts().max())


weeks = max(span_days / 7, 1)
months = max(span_days / 30.44, 1)
share = games["time_class"].value_counts(normalize=True)
main_tc = share.idxmax()

ui.answer(
    "How much do you play?",
    f"You play about {len(games) / active_days:.0f} games on the days you play, "
    f"around {len(games) / weeks:.0f} a week.",
    f"You've played on {active_days:,} of the {span_days:,} days since your first game. "
    f"{main_tc.title()} makes up {ui.pct(share.max())} of your games.",
)

busiest = per_day.idxmax()
c = st.columns(4)
c[0].metric("Games per week", f"{len(games) / weeks:.0f}", help="Average since your first game", border=True)
c[1].metric("Games per month", f"{len(games) / months:.0f}", help="Average since your first game", border=True)
c[2].metric("Most in one day", f"{per_day.max():,}", delta=f"{busiest:%d %b %Y}",
            delta_color="off", delta_arrow="off", border=True)
c[3].metric("Longest run of days", ui.plural(longest_daily_streak(games["day"]), "day"),
            help="Days in a row with at least one game", border=True)

# ---------------------------------------------------------------- GitHub-style calendar
ui.section("Every day you played")
years = sorted(games["when"].dt.year.unique(), reverse=True)
periods = ["last12"] + [int(y) for y in years] if len(years) > 1 else ["last12"]
period = st.segmented_control(
    "Period", periods, default="last12", key="activity_period", label_visibility="collapsed",
    format_func=lambda p: "Last 12 months" if p == "last12" else str(p),
) or "last12"

if period == "last12":
    end = today
    start = end - pd.Timedelta(days=364)
else:
    start, end = pd.Timestamp(period, 1, 1), pd.Timestamp(period, 12, 31)
start = start - pd.Timedelta(days=start.weekday())  # weeks start on Monday
days = pd.date_range(start, end, freq="D")
counts = per_day.reindex(days, fill_value=0)
results = games[games["day"].between(start, end)].groupby(["day", "result"]).size().unstack(fill_value=0)
results = results.reindex(days, fill_value=0).reindex(columns=["win", "draw", "loss"], fill_value=0)

week_idx = ((days - start).days // 7).to_numpy()
weekday = days.weekday.to_numpy()
n_weeks = int(week_idx.max()) + 1
levels, _ = ui.activity_levels(counts.to_numpy())
z = np.full((7, n_weeks), np.nan)
text = np.empty((7, n_weeks), dtype=object)
z[weekday, week_idx] = levels
for d, w, wd, n, (wi, dr, lo) in zip(days, week_idx, weekday, counts.to_numpy(), results.to_numpy()):
    text[wd, w] = (f"{d:%A %d %b %Y}<br>No games" if n == 0 else
                   f"{d:%A %d %b %Y}<br>{n} game{'s' if n != 1 else ''}: {wi} won, {dr} drawn, {lo} lost")

month_starts = [(w, d) for d, w in zip(days, week_idx) if d.day == 1]
fig = go.Figure(go.Heatmap(
    z=z, x=list(range(n_weeks)), y=ui.DAYS, text=text, hovertemplate="%{text}<extra></extra>",
    colorscale=ui.level_scale(), zmin=0, zmax=4.999, showscale=False, xgap=3, ygap=3,
))
ui.square_cells(fig, rows=7, cols=n_weeks, cell=14)
fig.update_xaxes(side="top", tickvals=[w for w, _ in month_starts], ticktext=[f"{d:%b}" for _, d in month_starts])
fig.update_yaxes(tickvals=[0, 2, 4], ticktext=["Mon", "Wed", "Fri"])
with st.container(key="calendar"):
    ui.show(fig)
ui.scroll_to_end("calendar")
in_period = int(counts.sum())
ui.level_legend()
ui.note(f"{ui.plural(in_period, 'game')} in this period. Hover a square for that day's results.")

# ---------------------------------------------------------------- volume over time
ui.section("Games over time")
RANGES = {
    "7d": ("Last 7 days", 7, "D"),
    "30d": ("Last 30 days", 30, "D"),
    "12m": ("Last 12 months", 365, "W"),
    "all": ("All time", None, "M"),
}
choice = st.segmented_control("Range", list(RANGES), default="7d", key="activity_range",
                              format_func=lambda r: RANGES[r][0], label_visibility="collapsed") or "7d"
label, n_days, grain = RANGES[choice]

if grain == "D":
    period_start = today - pd.Timedelta(days=n_days - 1)
    buckets = pd.date_range(period_start, today, freq="D")
    key = games["day"]
    fmt = (lambda d: f"{d:%a %d}") if n_days <= 7 else (lambda d: f"{d:%d %b}")
    unit = "day"
elif grain == "W":
    period_start = today - pd.Timedelta(days=n_days - 1)
    period_start -= pd.Timedelta(days=period_start.weekday())
    buckets = pd.date_range(period_start, today, freq="W-MON")
    key = games["day"] - pd.to_timedelta(games["day"].dt.weekday, unit="D")
    fmt = lambda d: f"{d:%d %b}"  # noqa: E731
    unit = "week"
else:
    period_start = first_day.replace(day=1)
    buckets = pd.date_range(period_start, today, freq="MS")
    key = games["day"].dt.to_period("M").dt.to_timestamp()
    fmt = lambda d: f"{d:%b %Y}"  # noqa: E731
    unit = "month"

in_range = games[games["day"] >= period_start].assign(bucket=key)
table = in_range.groupby(["bucket", "time_class"]).size().unstack(fill_value=0).reindex(buckets, fill_value=0)
table = table.reindex(columns=ui.order_time_classes(table.columns))
totals = table.sum(axis=1)
x = [fmt(d) for d in table.index]

if totals.sum() == 0:
    ui.note(f"No games in the {label.lower()}.")
else:
    busiest = totals.idxmax()
    per = totals.sum() / len(totals)
    played = int((totals > 0).sum())
    ui.note(f"{ui.plural(int(totals.sum()), 'game')} in the {label.lower()}, {per:.1f} per {unit} on average. "
            f"You played in {played} of {len(totals)} {unit}s. Busiest {unit}: {fmt(busiest)}, with {int(totals.max())}.")
    fig = go.Figure()
    for tc in table.columns:
        fig.add_trace(go.Bar(
            x=x, y=table[tc], name=tc.title(), marker_color=ui.TC_COLORS.get(tc, ui.NEUTRAL),
            hovertemplate=f"{tc.title()}: %{{y}}<extra></extra>",
        ))
    if len(x) <= 40:
        fig.add_trace(go.Scatter(
            x=x, y=totals, mode="text", text=[str(int(t)) if t else "" for t in totals],
            textposition="top center", hoverinfo="skip", showlegend=False, cliponaxis=False,
        ))
    ui.style(fig, height=320)
    fig.update_layout(barmode="stack", showlegend=True, bargap=0.25, legend=dict(orientation="h", y=1.14, x=0),
                      hovermode="x unified")
    fig.update_xaxes(type="category", tickangle=0, nticks=16 if len(x) > 16 else None)
    fig.update_yaxes(range=[0, totals.max() * 1.18], title=f"Games per {unit}")
    ui.show(fig)

# ---------------------------------------------------------------- what you play
ui.section("What you play")
left, right = st.columns([2, 3], gap="large")
with left:
    by_tc = games.groupby("time_class").agg(games=("result", "size"), won=("result", lambda r: (r == "win").mean()))
    by_tc = by_tc.reindex(ui.order_time_classes(by_tc.index))
    fig = go.Figure(go.Bar(
        y=[t.title() for t in by_tc.index], x=by_tc["games"], orientation="h",
        marker_color=[ui.TC_COLORS.get(t, ui.NEUTRAL) for t in by_tc.index],
        text=[f"{g:,}  ({g / len(games):.0%})" for g in by_tc["games"]], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x} games<extra></extra>",
    ))
    ui.style(fig, height=60 + 44 * len(by_tc))
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(visible=False, range=[0, by_tc["games"].max() * 1.4])
    ui.show(fig)
with right:
    tcs = (games.assign(control=games["time_control"].map(ui.describe_time_control))
           .groupby(["control", "time_class"])
           .agg(games=("result", "size"), win_rate=("result", lambda r: (r == "win").mean() * 100),
                last=("when", "max"))
           .reset_index().sort_values("games", ascending=False))
    tcs["share"] = tcs["games"] / len(games) * 100
    tcs["time_class"] = tcs["time_class"].str.title()
    st.dataframe(
        tcs[["control", "time_class", "games", "share", "win_rate", "last"]].head(8),
        hide_index=True, width="stretch",
        column_config={
            "control": st.column_config.TextColumn("Time control"),
            "time_class": st.column_config.TextColumn("Type"),
            "games": st.column_config.NumberColumn("Games"),
            "share": st.column_config.NumberColumn("Share", format="%.0f%%"),
            "win_rate": st.column_config.ProgressColumn("Win rate", format="%.0f%%", min_value=0, max_value=100),
            "last": st.column_config.DateColumn("Last played", format="D MMM YYYY"),
        },
    )
