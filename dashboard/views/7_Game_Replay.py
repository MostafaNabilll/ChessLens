import io

import chess
import chess.pgn
import chess.svg
import plotly.graph_objects as go
import streamlit as st

import data
import ui
from chesslens import engine

RESULT_WORDS = {"win": "Won", "loss": "Lost", "draw": "Drew"}
HOW = {
    "checkmated": "by checkmate", "resigned": "by resignation", "timeout": "on time", "abandoned": "by abandonment",
    "agreed": "by agreement", "repetition": "by repetition", "stalemate": "by stalemate",
    "insufficient": "by insufficient material", "timevsinsufficient": "on time vs insufficient material",
    "50moves": "by the 50-move rule",
}
MARK = {"inaccuracy": ("?!", "#B08A3E"), "mistake": ("?", "#C26A2E"), "blunder": ("??", ui.LOSS)}
BOARD_COLORS = {
    "square light": "#E9EBE4", "square dark": "#8FA593",
    "square light lastmove": "#D9DFA6", "square dark lastmove": "#A9B970",
    "margin": "#17202B", "coord": "#E9EBE4",
}

user = st.session_state.player
version = data.version(user)
games = data.games(user, version)

f1, f2 = st.columns([3, 2])
with f1:
    tc = ui.time_class_picker(games["time_class"], key="review_tc",
                              default=games["time_class"].iloc[-1])
with f2:
    result = st.segmented_control("Result", ["all", "win", "loss", "draw"], default="all", key="review_result",
                                  format_func=lambda r: {"all": "All", "win": "Won", "loss": "Lost", "draw": "Drawn"}[r],
                                  label_visibility="collapsed") or "all"

g = games[games["time_class"] == tc]
if result != "all":
    g = g[g["result"] == result]
g = g.sort_values("end_at", ascending=False).head(200).copy()
if g.empty:
    ui.empty_state("No games match these filters.")

g["when"] = ui.to_local(g["end_at"])
g["label"] = [
    f"{w:%d %b %Y, %H:%M}.  {RESULT_WORDS[r]} as {c} vs {o} ({orating}), {op or 'opening not tagged'}"
    for w, r, c, o, orating, op in zip(g["when"], g["result"], g["player_color"], g["opponent_username"],
                                       g["opponent_rating"], g["opening_family"])
]
game_id = st.selectbox("Game", g["game_id"], format_func=dict(zip(g["game_id"], g["label"])).get,
                       key="review_game", help="Your 200 most recent games for these filters")
row = g[g["game_id"] == game_id].iloc[0]

pgn_text = data.pgn(user, game_id)
game = chess.pgn.read_game(io.StringIO(pgn_text)) if pgn_text else None
if game is None:
    ui.empty_state("This game's moves couldn't be read.")

# Moves, positions and clock times
board = game.board()
positions, moves, sans, spent = [board.copy()], [], [], []
start_clock = None
tc_str = str(row["time_control"])
if "/" not in tc_str:
    try:
        start_clock = int(tc_str.split("+")[0])
    except ValueError:
        pass
last_clock = [start_clock, start_clock]
for i, node in enumerate(game.mainline()):
    sans.append(board.san(node.move))
    moves.append(node.move)
    board.push(node.move)
    positions.append(board.copy())
    clk = node.clock()
    side = i % 2
    if clk is not None and last_clock[side] is not None:
        spent.append(max(0.0, last_clock[side] - clk))
        last_clock[side] = clk
    else:
        spent.append(None)
total = len(moves)

if st.session_state.get("review_loaded") != game_id:
    st.session_state.review_loaded = game_id
    st.session_state.ply = 0
st.session_state.ply = min(st.session_state.get("ply", 0), total)

how = HOW.get(row["opponent_result_type"] if row["result"] == "win" else row["result_type"], "")
ui.answer(
    f"{row['when']:%A %d %B %Y}, {tc}",
    f"{RESULT_WORDS[row['result']]} {how} as {row['player_color']} against {row['opponent_username']}.",
    f"You were rated {row['player_rating']:,}, your opponent {row['opponent_rating']:,}. "
    f"{row['opening_name'] or 'Opening not tagged'}.",
)
st.markdown(f"[Open on chess.com]({row['game_url']})")

evals = engine.cached(game_id)
analysed = not evals.empty

if not analysed:
    st.write("")
    if st.button("Analyze this game with Stockfish", type="primary"):
        bar = st.progress(0.0, text="Starting the engine")
        waiting = st.empty()
        try:
            evals = engine.analyse(
                game_id, pgn_text,
                progress=lambda p: bar.progress(p, text=f"Analyzing positions ({p:.0%})"),
                on_wait=lambda: waiting.caption("Another game is being analyzed. Yours starts right after."),
            )
        except FileNotFoundError:
            st.error("Stockfish isn't installed. Put stockfish.exe in the bin folder of the project "
                     "(download it from stockfishchess.org), then try again.")
            st.stop()
        except Exception as exc:
            st.error(f"The analysis stopped with an error: {type(exc).__name__}: {exc}")
            st.stop()
        st.rerun()
    ui.note("Takes about a quarter of a second per position, so 20 to 40 seconds for most games. "
            "Once analyzed, the result is saved for everyone.")

me = row["player_color"]
them = "black" if me == "white" else "white"


def go_to(p):
    st.session_state.ply = max(0, min(total, p))


if analysed:
    mine, theirs = engine.summary(evals, me), engine.summary(evals, them)
    c = st.columns(5)
    c[0].metric("Your accuracy", f"{mine['accuracy']:.0f}%", border=True)
    c[1].metric("Opponent's accuracy", f"{theirs['accuracy']:.0f}%", border=True)
    c[2].metric("Your inaccuracies", mine["inaccuracy"], border=True)
    c[3].metric("Your mistakes", mine["mistake"], border=True)
    c[4].metric("Your blunders", mine["blunder"], border=True)

    sign = 1 if me == "white" else -1
    chances = [50.0] + [engine.win_chance(sign * e) for e in evals["eval_cp"]]
    fig = go.Figure(go.Scatter(
        x=list(range(total + 1)), y=chances, mode="lines", line=dict(color=ui.WIN, width=2),
        fill="tozeroy", fillcolor="rgba(78,127,89,0.12)",
        hovertemplate="After move %{x}: %{y:.0f}% winning chances<extra></extra>",
    ))
    mine_rows = evals[(evals["ply"] % 2 == (1 if me == "white" else 0)) & evals["classification"].isin(list(MARK))]
    if not mine_rows.empty:
        fig.add_trace(go.Scatter(
            x=mine_rows["ply"], y=[chances[p] for p in mine_rows["ply"]], mode="markers",
            marker=dict(size=9, color=[MARK[c][1] for c in mine_rows["classification"]]),
            customdata=mine_rows[["san", "classification"]],
            hovertemplate="%{customdata[0]}: %{customdata[1]}<extra></extra>",
        ))
    ui.reference_line(fig, 50)
    fig.add_vline(x=st.session_state.ply, line_color="rgba(128,128,128,0.6)", line_width=1)
    ui.style(fig, height=200, y_title="Your winning chances")
    fig.update_yaxes(range=[0, 100], ticksuffix="%")
    fig.update_xaxes(title="Move (half-moves)")
    ui.show(fig)

board_col, side_col = st.columns([5, 4], gap="large")

with board_col:
    ply = st.session_state.ply
    flipped = me == "black"
    svg = chess.svg.board(positions[ply], flipped=flipped, lastmove=moves[ply - 1] if ply else None,
                          size=None, colors=BOARD_COLORS, coordinates=True)
    if analysed:
        white_share = 50.0 if ply == 0 else engine.win_chance(evals.iloc[ply - 1]["eval_cp"])
        top, bottom = ("#F2F3EF", "#26303B") if flipped else ("#26303B", "#F2F3EF")
        top_pct = white_share if flipped else 100 - white_share
        bar = (f'<div style="flex:0 0 14px;align-self:stretch;display:flex;flex-direction:column;border-radius:2px;'
               f'overflow:hidden;border:1px solid rgba(128,128,128,0.35)" role="img" '
               f'aria-label="White winning chances {white_share:.0f}%">'
               f'<div style="background:{top};height:{top_pct}%"></div>'
               f'<div style="background:{bottom};flex:1"></div></div>')
    else:
        bar = ""
    st.markdown(f'<div class="cl-board" style="display:flex;gap:8px;max-width:560px">{bar}'
                f'<div style="flex:1;min-width:0">{svg}</div></div>', unsafe_allow_html=True)

    # A horizontal container stays on one row on phones, unlike columns
    with st.container(horizontal=True, gap="small"):
        st.button("", on_click=go_to, args=(0,), width="stretch", icon=":material/first_page:", help="Start")
        st.button("", on_click=go_to, args=(ply - 1,), width="stretch", icon=":material/chevron_left:", help="Back")
        st.button("", on_click=go_to, args=(ply + 1,), width="stretch", icon=":material/chevron_right:", help="Next")
        st.button("", on_click=go_to, args=(total,), width="stretch", icon=":material/last_page:", help="End")
    st.slider("Move", 0, total, key="ply", label_visibility="collapsed")

with side_col:
    ply = st.session_state.ply
    if ply:
        move_no = (ply + 1) // 2
        dots = "." if ply % 2 else "..."
        line = f"**{move_no}{dots} {sans[ply - 1]}**"
        if spent[ply - 1] is not None:
            line += f", {spent[ply - 1]:.1f}s on the clock" if spent[ply - 1] < 60 else f", {spent[ply - 1] / 60:.1f} min on the clock"
        if analysed:
            ev = evals.iloc[ply - 1]
            cls = ev["classification"]
            line += f". {cls.capitalize()}"
            if cls in MARK and ev["best_move"]:
                line += f", best was {ev['best_move']}"
            line += "."
        st.markdown(line)
    else:
        st.markdown("**Starting position.**")

    if analysed:
        key_moments = mine_rows.sort_values("win_chance_lost", ascending=False).head(4).sort_values("ply")
        if not key_moments.empty:
            ui.section("Your biggest mistakes")
            for km in key_moments.itertuples():
                label = f"{(km.ply + 1) // 2}{'.' if km.ply % 2 else '...'} {km.san}{MARK[km.classification][0]}, best was {km.best_move}"
                st.button(label, key=f"km{km.ply}", on_click=go_to, args=(km.ply,), type="tertiary")

    ui.section("Moves")
    cls_by_ply = dict(zip(evals["ply"], evals["classification"])) if analysed else {}

    def cell(p):
        if p > total:
            return "<td></td><td></td>"
        mark = MARK.get(cls_by_ply.get(p), ("", ""))
        weight = "font-weight:700;background:rgba(78,127,89,0.18);border-radius:2px;" if p == ply else ""
        t = spent[p - 1]
        t_txt = "" if t is None else (f"{t:.0f}s" if t < 60 else f"{t / 60:.0f}m")
        return (f'<td style="padding:2px 6px;{weight}">{ui.esc(sans[p - 1])}'
                f'<span style="color:{mark[1]};font-weight:700">{mark[0]}</span></td>'
                f'<td style="padding:2px 8px 2px 0;opacity:.55;font-size:0.8rem;text-align:right">{t_txt}</td>')

    rows = "".join(
        f'<tr><td style="padding:2px 8px 2px 0;opacity:.55;text-align:right">{(p + 1) // 2}.</td>{cell(p)}{cell(p + 1)}</tr>'
        for p in range(1, total + 1, 2)
    )
    st.markdown(
        f'<div style="max-height:360px;overflow-y:auto;border:1px solid rgba(128,128,128,0.25);border-radius:4px;'
        f'padding:6px 8px"><table style="border-collapse:collapse;width:100%;font-size:0.92rem">{rows}</table></div>',
        unsafe_allow_html=True,
    )
    result_header = game.headers.get("Result", "")
    if result_header and result_header != "*":
        st.caption(f"Result {result_header}")
