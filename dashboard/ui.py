"""Shared look and building blocks for every page."""
import html
import math
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

WIN = "#4E7F59"
LOSS = "#B5434E"
DRAW = "#9AA096"
NEUTRAL = "#B9BEB5"
GRID = "rgba(128,128,128,0.16)"
SERIES = ["#4E7F59", "#3E5C76", "#B08A3E", "#6E5B8C", "#5E8C8A", "#8A6E5B"]  # no red: red means losing
TIME_CLASS_ORDER = ["rapid", "blitz", "bullet", "daily"]
TC_COLORS = {"bullet": "#B08A3E", "blitz": "#3E5C76", "rapid": "#4E7F59", "daily": "#6E5B8C"}
# GitHub-style activity levels: empty, then four shades of board green. Translucent, so they work in dark mode.
LEVEL_COLORS = ["rgba(128,128,128,0.14)", "rgba(78,127,89,0.32)", "rgba(78,127,89,0.55)",
                "rgba(78,127,89,0.78)", "rgba(78,127,89,1)"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

CSS = """
<style>
  .block-container { max-width: 1120px; padding-top: 5.25rem; padding-bottom: 4rem; }
  .stMarkdown p.cl-question { opacity: 0.68; font-size: 0.95rem; margin: 0 0 0.4rem 0; }
  .stMarkdown p.cl-answer { font-size: 2rem !important; line-height: 1.2; font-weight: 600; letter-spacing: -0.012em;
    max-width: 34ch; margin: 0 0 0.75rem 0; text-wrap: balance; }
  .stMarkdown p.cl-detail { opacity: 0.72; font-size: 1.02rem; line-height: 1.55; max-width: 68ch; margin: 0 0 1.25rem 0; }
  .stMarkdown p.cl-note { opacity: 0.72; font-size: 0.92rem; line-height: 1.5; max-width: 68ch; margin: 0; }
  .stMarkdown p.cl-section { font-weight: 600; font-size: 1.08rem; margin: 2rem 0 0.15rem 0; }
  .stMarkdown p.cl-wordmark { font-weight: 700; font-size: 1.2rem; letter-spacing: -0.015em; margin: 0; }
  .stMarkdown p.cl-player { font-weight: 600; font-size: 1.05rem; word-break: break-all; margin: 1.25rem 0 0 0; }
  .stMarkdown p.cl-hero { font-size: 2.75rem !important; line-height: 1.08; font-weight: 650; letter-spacing: -0.022em;
    max-width: 19ch; margin: 3.5rem 0 1rem 0; text-wrap: balance; }
  .cl-strip { display: flex; height: 8px; border-radius: 2px; overflow: hidden; margin: 0.5rem 0 0.3rem 0; }
  .cl-strip span { display: block; height: 100%; }
  .cl-strip-legend { font-size: 0.84rem; opacity: 0.72; margin-bottom: 0.5rem; }
  .cl-board svg { width: 100%; height: auto; display: block; }
  .cl-sum table, .cl-sum tr, .cl-sum td, .cl-sum th { border: none !important; background: transparent !important; }
  /* Game review scoresheet */
  .st-key-movelist { gap: 0 !important; }
  .st-key-movelist [class*="st-key-mr"] { padding: 1px 4px; border-radius: 4px; flex-wrap: nowrap !important; }
  .st-key-movelist > div:nth-child(even) [class*="st-key-mr"] { background: rgba(128,128,128,0.08); }
  .st-key-movelist [data-testid="stElementContainer"] { margin: 0 !important; }
  .st-key-movelist .stMarkdown p, .st-key-movelist .stMarkdown div { margin: 0 !important; }
  .st-key-movelist button { min-height: 30px !important; padding: 2px 10px !important; justify-content: flex-start !important; }
  .st-key-movelist button > div { justify-content: flex-start !important; width: 100%; }
  .st-key-movelist button p { font-size: 0.95rem; }
  .st-key-movelist [data-testid="stBaseButton-primary"] p,
  .st-key-movelist [data-testid="stBaseButton-primary"] span { color: #ffffff !important; }
  [class*="st-key-mistake-"] { flex-wrap: nowrap !important; }
  [class*="st-key-mistake-"] > div:first-child { flex: 1 1 auto; min-width: 0; }
  .st-key-board-nav { margin-top: 0.5rem; }
  /* Metric labels and notes wrap instead of being cut off with "..." on narrow cards */
  [data-testid="stMetricLabel"] *, [data-testid="stMetricDelta"] * { white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
  [data-testid="stMetricDelta"] { height: auto !important; }
  /* Metric cards in a row all take the height of the tallest one */
  [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:has(> [data-testid="stMetric"]) { flex: 1 1 auto; }
  [data-testid="stColumn"] [data-testid="stMetric"] { height: 100%; box-sizing: border-box; }
  @media (max-width: 640px) {
    .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 3.5rem; }
    .stMarkdown p.cl-answer { font-size: 1.45rem !important; }
    .stMarkdown p.cl-hero { font-size: 2rem !important; margin-top: 1.5rem; }
    .stMarkdown p.cl-section { margin-top: 1.5rem; }
    /* Metric cards two per row instead of one per row */
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) {
      display: grid !important; grid-template-columns: 1fr 1fr; grid-auto-rows: 1fr; gap: 0.5rem !important; }
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"] {
      min-width: 0 !important; width: auto !important; }
    [data-testid="stMetric"] { padding: 0.65rem 0.75rem; }
    [data-testid="stMetricValue"] { font-size: 1.35rem !important; }
    [data-testid="stMetricLabel"] p { font-size: 0.8rem !important; }
    /* Wide grids scroll sideways instead of squashing */
    .st-key-calendar { overflow-x: auto; -webkit-overflow-scrolling: touch; }
    .st-key-calendar > [data-testid="stElementContainer"],
    .st-key-calendar [data-testid="stPlotlyChart"] { min-width: 820px; width: 820px !important; flex: 0 0 auto; }
  }
</style>
"""


# Surface colours for the card look, one set per theme. Page backgrounds come from .streamlit/config.toml.
PALETTES = {
    "light": {"surface": "#FFFFFF", "border": "#E3E6DF", "ink": "#17202B", "muted": "#5D6762",
              "pill": "#17202B", "pill-ink": "#FFFFFF", "sidebar": "#FFFFFF", "avatar": "#E3E6DE",
              "shadow": "0 1px 2px rgba(23,32,43,.05), 0 8px 24px -18px rgba(23,32,43,.28)"},
    "dark": {"surface": "#222A33", "border": "#323B46", "ink": "#E6E8E3", "muted": "#A3AAA6",
             "pill": "#E6E8E3", "pill-ink": "#1A2027", "sidebar": "#1F262E", "avatar": "#2F3843",
             "shadow": "0 1px 2px rgba(0,0,0,.3), 0 10px 28px -18px rgba(0,0,0,.7)"},
}


def _vars(palette: dict) -> str:
    return "".join(f"--cl-{k}: {v};" for k, v in palette.items())


def theme_vars() -> str:
    """CSS variables for the current theme. Streamlit follows the computer's light or dark setting
    unless the visitor picks one in the menu; st.context.theme reports which one is showing."""
    try:
        kind = st.context.theme.type
    except Exception:
        kind = None
    if kind in PALETTES:
        return f":root {{ {_vars(PALETTES[kind])} }}"
    # Before the first report from the browser, follow the computer's setting
    return (f":root {{ {_vars(PALETTES['light'])} }} "
            f"@media (prefers-color-scheme: dark) {{ :root {{ {_vars(PALETTES['dark'])} }} }}")


POLISH = """
  /* Cards: metrics and charts sit on raised surfaces */
  [data-testid="stMetric"] { background: var(--cl-surface) !important; border: 1px solid var(--cl-border) !important;
    border-radius: 14px !important; padding: 18px 20px 14px !important; box-shadow: var(--cl-shadow) !important; }
  [data-testid="stMetricValue"] { font-weight: 700 !important; letter-spacing: -0.03em !important; }
  [data-testid="stMetricLabel"] p { color: var(--cl-muted) !important; font-weight: 500 !important; }
  [data-testid="stMetric"] svg { background: transparent !important; }
  [data-testid="stMetric"] svg rect.background { fill: transparent !important; }
  [data-testid="stPlotlyChart"] { background: var(--cl-surface); border: 1px solid var(--cl-border);
    border-radius: 14px; padding: 0 !important; overflow: hidden; box-shadow: var(--cl-shadow); }
  .cl-strip { border-radius: 999px !important; }
  /* One control style: the selected menu item and option are dark pills (light pills in dark mode) */
  [data-testid="stTopNavLink"] { border-radius: 999px !important; padding: 6px 11px !important; }
  [data-testid="stTopNavLink"][aria-current="page"] { background: var(--cl-pill) !important; }
  [data-testid="stTopNavLink"][aria-current="page"] * { color: var(--cl-pill-ink) !important; }
  [data-testid="stButtonGroup"] button { border-radius: 999px !important; margin-right: 4px !important;
    border: 1px solid var(--cl-border) !important; }
  [data-testid="stButtonGroup"] button[kind$="Active"] { background: var(--cl-pill) !important;
    border-color: var(--cl-pill) !important; }
  [data-testid="stButtonGroup"] button[kind$="Active"] * { color: var(--cl-pill-ink) !important; }
  button[data-testid^="stBaseButton-primary"] { border-radius: 12px !important; background: var(--cl-pill) !important;
    border-color: var(--cl-pill) !important; }
  button[data-testid^="stBaseButton-primary"] * { color: var(--cl-pill-ink) !important; }
  [data-testid="stTextInputRootElement"] { border-radius: 12px !important; background: var(--cl-surface) !important;
    border: 1px solid var(--cl-border) !important; }
  [data-testid="stTextInputRootElement"] input { background: var(--cl-surface) !important; }
  /* Top bar: menu centred, player in the top right corner */
  [data-testid="stToolbar"] .rc-overflow { flex: 0 1 auto !important; width: calc(100% - 380px) !important;
    margin: 0 auto !important; justify-content: center !important; }
  .st-key-cl-userchip { position: fixed; top: 9px; right: 58px; z-index: 999991; width: auto !important; }
  .st-key-cl-userchip button { display: flex; align-items: center; gap: 8px; min-height: 0 !important;
    padding: 4px 12px 4px 4px !important; border-radius: 999px !important; background: var(--cl-surface) !important;
    border: 1px solid var(--cl-border) !important; box-shadow: var(--cl-shadow); max-width: 190px; }
  .st-key-cl-userchip button::before { width: 28px; height: 28px; flex: 0 0 28px; border-radius: 50%;
    background: var(--cl-avatar); color: var(--cl-ink); font-size: 0.72rem; font-weight: 700;
    display: flex; align-items: center; justify-content: center; }
  .st-key-cl-userchip button p { font-weight: 600; font-size: 0.88rem; color: var(--cl-ink); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; margin: 0; }
  .st-key-cl-userchip button [data-testid="stIconMaterial"] { font-size: 1.05rem; color: var(--cl-muted); }
  [data-testid="stPopoverBody"] { border-radius: 14px !important; border: 1px solid var(--cl-border) !important;
    box-shadow: var(--cl-shadow), 0 18px 40px -20px rgba(0,0,0,.35) !important; min-width: 260px; }
  [data-testid="stPopoverBody"] p.cl-player { font-weight: 600; margin: 0; }
  [data-testid="stPopoverBody"] button { border-radius: 999px !important; }
  [data-testid="stSelectbox"] [data-baseweb="select"] > div { border-radius: 12px !important;
    background: var(--cl-surface) !important; border: 1px solid var(--cl-border) !important; }
  @media (max-width: 640px) {
    .st-key-cl-userchip { right: 50px; top: 8px; }
    .st-key-cl-userchip button { padding: 3px !important; width: 36px !important; min-width: 0 !important; justify-content: center; }
    .st-key-cl-userchip button > * { display: none !important; }
    .st-key-cl-userchip button p, .st-key-cl-userchip button [data-testid="stIconMaterial"] { display: none; }
    [data-testid="stToolbar"] .rc-overflow { width: auto !important; }
  }
  /* Sidebar */
  [data-testid="stSidebar"] { background: var(--cl-sidebar) !important; border-right: 1px solid var(--cl-border); }
  [data-testid="stSidebar"] button[data-testid^="stBaseButton-secondary"] { border-radius: 999px !important;
    background: var(--cl-surface) !important; border: 1px solid var(--cl-border) !important; }
  .cl-user { display: flex; align-items: center; gap: 10px; margin: 1.1rem 0 0.2rem 0; }
  .cl-avatar { flex: none; width: 38px; height: 38px; border-radius: 50%; background: var(--cl-avatar);
    display: inline-flex; align-items: center; justify-content: center; font-weight: 700; font-size: 0.85rem;
    letter-spacing: 0.02em; color: var(--cl-ink); }
  .cl-user b { font-weight: 600; font-size: 1.02rem; word-break: break-all; color: var(--cl-ink); }
  /* Welcome screen card */
  .cl-sample { display: flex; justify-content: center; padding: 2.5rem 0 1rem 0; }
  .cl-sample img { width: min(100%, 380px); border-radius: 16px; box-shadow: var(--cl-shadow), 0 30px 60px -34px rgba(0,0,0,.5);
    transform: rotate(2.5deg); animation: cl-float 6s ease-in-out infinite; }
  @keyframes cl-float { 50% { transform: rotate(2.5deg) translateY(-8px); } }
  @media (prefers-reduced-motion: reduce) { .cl-sample img { animation: none; } }
"""


def inject_css():
    st.html(CSS.replace("</style>", f"{theme_vars()}\n{POLISH}</style>"))


def initials(username: str) -> str:
    """'maxime-ana' -> 'MA', 'hikaru' -> 'HI'."""
    parts = [p for p in re.split(r"[-_]", username) if p]
    return (parts[0][0] + parts[1][0] if len(parts) > 1 else username[:2]).upper()


def scroll_to_end(key: str):
    """Scroll a horizontally scrolling container to its right edge (newest data), like GitHub on phones."""
    st.html(
        f"""<script>
        (function go(tries) {{
          const el = window.parent.document.querySelector('.st-key-{key}') || document.querySelector('.st-key-{key}');
          if (el && el.scrollWidth > el.clientWidth) {{ el.scrollLeft = el.scrollWidth; return; }}
          if (tries > 0) setTimeout(() => go(tries - 1), 250);
        }})(20);
        </script>""",
        unsafe_allow_javascript=True,
    )


def esc(text) -> str:
    return html.escape(str(text))


def answer(question: str, headline: str, detail: str = ""):
    """The top of every analysis page: the question, then the answer in plain words."""
    parts = [f'<p class="cl-question">{esc(question)}</p>', f'<p class="cl-answer">{esc(headline)}</p>']
    if detail:
        parts.append(f'<p class="cl-detail">{esc(detail)}</p>')
    st.markdown("".join(parts), unsafe_allow_html=True)


def section(title: str, note: str = ""):
    st.markdown(f'<p class="cl-section">{esc(title)}</p>', unsafe_allow_html=True)
    if note:
        st.markdown(f'<p class="cl-note">{esc(note)}</p>', unsafe_allow_html=True)


def note(text: str):
    st.markdown(f'<p class="cl-note">{esc(text)}</p>', unsafe_allow_html=True)


def split_pct(values) -> list[int]:
    """Whole percentages that always add up to 100 (largest remainder), so 52 / 4 / 45 can't happen."""
    values = [max(float(v), 0.0) for v in values]
    total = sum(values)
    if total == 0:
        return [0] * len(values)
    exact = [100 * v / total for v in values]
    floors = [math.floor(x) for x in exact]
    by_remainder = sorted(range(len(values)), key=lambda i: exact[i] - floors[i], reverse=True)
    for i in by_remainder[: 100 - sum(floors)]:
        floors[i] += 1
    return floors


def wdl_pct(wins: float, draws: float, losses: float) -> tuple[int, int, int]:
    """Win, draw and loss percentages that always add up to 100. Wins and losses round the same
    way as pct() everywhere else, and draws take the rest, so the win rate matches the headline."""
    total = (wins + draws + losses) or 1
    half_up = lambda x: math.floor(100 * x / total + 0.5)  # noqa: E731
    w, l = half_up(wins), half_up(losses)
    d = 100 - w - l
    if d < 0:  # no draws and both halves rounded up
        l, d = l + d, 0
    return w, d, l


def result_strip(wins: float, draws: float, losses: float, label: str = ""):
    """A win/draw/loss bar, like the tally at the bottom of a scoresheet."""
    w, d, l = wdl_pct(wins, draws, losses)
    label_line = f'<div class="cl-strip-legend" style="margin-bottom:0">{label}</div>' if label else ""
    st.markdown(
        f'<div class="cl-strip" role="img" aria-label="{w}% wins, {d}% draws, {l}% losses">'
        f'<span style="width:{w}%;background:{WIN}"></span>'
        f'<span style="width:{d}%;background:{DRAW}"></span>'
        f'<span style="width:{l}%;background:{LOSS}"></span></div>'
        f'{label_line}<div class="cl-strip-legend">{w}% won, {d}% drawn, {l}% lost</div>',
        unsafe_allow_html=True,
    )


def pct(x, digits=0) -> str:
    """Percent with half-up rounding, matching what chart tooltips show (0.625 -> 63%)."""
    if x is None or pd.isna(x):
        return "n/a"
    scale = 10 ** digits
    value = math.floor(float(x) * 100 * scale + 0.5) / scale
    return f"{value:.{digits}f}%"


def signed(x) -> str:
    return f"{x:+.0f}"


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def order_time_classes(values) -> list:
    values = list(dict.fromkeys(values))
    return sorted(values, key=lambda v: TIME_CLASS_ORDER.index(v) if v in TIME_CLASS_ORDER else 99)


def time_class_picker(options, key: str, default=None, allow_all=False):
    """Segmented control for rapid / blitz / bullet / daily."""
    options = order_time_classes(options)
    if allow_all:
        options = ["all"] + options
    if not options:
        return None
    if default not in options:
        default = "rapid" if "rapid" in options else options[0]
    choice = st.segmented_control(
        "Time control", options, default=default, key=key,
        format_func=lambda v: "All" if v == "all" else v.title(), label_visibility="collapsed",
    )
    return choice or default


def local_tz() -> str:
    try:
        return st.context.timezone or "UTC"
    except Exception:
        return "UTC"


def to_local(series: pd.Series) -> pd.Series:
    """UTC timestamps to the visitor's time zone, as naive local times."""
    s = pd.to_datetime(series, utc=True)
    try:
        return s.dt.tz_convert(local_tz()).dt.tz_localize(None)
    except Exception:
        return s.dt.tz_localize(None)


def style(fig: go.Figure, height=360, y_pct=False, y_title=None, x_title=None) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=14, r=14, t=22, b=14),
        showlegend=False,
        bargap=0.35,
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(font_size=13),
        coloraxis_showscale=False,
        colorway=SERIES,
    )
    fig.update_xaxes(showgrid=False, title=x_title, zeroline=False)
    fig.update_yaxes(gridcolor=GRID, title=y_title, zeroline=False, rangemode="tozero")
    if y_pct:
        fig.update_yaxes(tickformat=".0%")
    return fig


CHART_CONFIG = {
    "displayModeBar": False,   # no zoom/pan toolbar
    "scrollZoom": False,       # scrolling the page never zooms a chart
    "doubleClick": False,
    "showTips": False,
    "responsive": True,
}


def show(fig: go.Figure):
    """Render a chart as read-only: tap or hover shows values, nothing zooms or drags."""
    fig.update_layout(dragmode=False, hoverlabel=dict(font_size=13))
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    st.plotly_chart(fig, width="stretch", config=CHART_CONFIG)


def reference_line(fig: go.Figure, y: float, label: str = ""):
    """Dotted line for a baseline. Explain it in the section note, not on the chart."""
    fig.add_hline(y=y, line_dash="dot", line_color="rgba(128,128,128,0.8)", line_width=1.25)


def activity_levels(counts):
    """Map game counts to levels 0-4 using quartiles of the non-zero values, like GitHub."""
    import numpy as np
    arr = np.asarray(counts, dtype=float)
    nonzero = arr[arr > 0]
    if nonzero.size == 0:
        return np.zeros_like(arr), [0, 0, 0]
    cuts = np.quantile(nonzero, [0.25, 0.5, 0.75])
    levels = np.where(arr <= 0, 0, 1 + np.searchsorted(cuts, arr, side="left").clip(0, 3))
    return levels, cuts


def level_scale():
    """Discrete colour scale for levels 0-4 (use zmin=0, zmax=4)."""
    scale = []
    for i, colour in enumerate(LEVEL_COLORS):
        scale += [[i / 5, colour], [(i + 1) / 5, colour]]
    return scale


def level_legend(less="Fewer games", more="More games"):
    boxes = "".join(f'<span style="display:inline-block;width:11px;height:11px;border-radius:2px;'
                    f'background:{c};margin:0 2px;vertical-align:-1px"></span>' for c in LEVEL_COLORS)
    st.markdown(f'<p class="cl-note" style="text-align:right;max-width:none">{less} {boxes} {more}</p>', unsafe_allow_html=True)


def square_cells(fig, rows: int, cols: int, cell: int = 16):
    """Make heatmap cells square, like a GitHub contribution graph."""
    fig.update_yaxes(scaleanchor="x", scaleratio=1, autorange="reversed", showgrid=False, zeroline=False,
                     constrain="domain")
    fig.update_xaxes(showgrid=False, zeroline=False, constrain="domain")
    fig.update_layout(height=max(160, rows * (cell + 4) + 70), plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)", margin=dict(l=8, r=8, t=24, b=8))
    return fig


def describe_time_control(tc: str) -> str:
    """'180+2' -> '3+2', '600' -> '10 min', '1/86400' -> 'Daily, 1 day per move'."""
    tc = str(tc)
    if "/" in tc:
        days = int(tc.split("/")[1]) // 86400
        return f"Daily, {days} day{'s' if days != 1 else ''} per move"
    base, _, inc = tc.partition("+")
    try:
        minutes = int(base) / 60
    except ValueError:
        return tc
    m = f"{minutes:g}"
    return f"{m}+{inc}" if inc and inc != "0" else f"{m} min"


def empty_state(text: str):
    st.markdown(f'<p class="cl-detail">{esc(text)}</p>', unsafe_allow_html=True)
    st.stop()
