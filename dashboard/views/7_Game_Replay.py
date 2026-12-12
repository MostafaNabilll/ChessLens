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
# symbol, colour, label, markdown colour for the move list
MOVE_TYPES = {
    "best": ("★", "#4E7F59", "Best move", "green"),
    "excellent": ("!", "#6E9E62", "Excellent", "green"),
    "good": ("✓", "#8E9F86", "Good", "gray"),
    "inaccuracy": ("?!", "#C9971F", "Inaccuracy", "orange"),
    "mistake": ("?", "#DD7A34", "Mistake", "orange"),
    "blunder": ("??", "#C4505C", "Blunder", "red"),
}
BAD = ("inaccuracy", "mistake", "blunder")
BOARD_COLORS = {
    "square light": "#E9EBE4", "square dark": "#8FA593",
    "square light lastmove": "#D9DFA6", "square dark lastmove": "#A9B970",
    "margin": "#17202B", "coord": "#E9EBE4",
}
SQUARE, MARGIN = 45, 15  # python-chess SVG geometry (viewBox 390 x 390 with coordinates)

user = st.session_state.player
version = data.version(user)
games = data.games(user, version)

# ---------------------------------------------------------------- choose a game
f1, f2 = st.columns([3, 2])
with f1:
    tc = ui.time_class_picker(games["time_class"], key="review_tc", default=games["time_class"].iloc[-1])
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
                       key="review_game")
row = g[g["game_id"] == game_id].iloc[0]

pgn_text = data.pgn(user, game_id)
game = chess.pgn.read_game(io.StringIO(pgn_text)) if pgn_text else None
if game is None:
    ui.empty_state("This game's moves couldn't be read.")

# ---------------------------------------------------------------- moves, positions, clocks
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


def move_name(p: int) -> str:
    return f"{(p + 1) // 2}{'.' if p % 2 else '...'} {sans[p - 1]}"


def clock_text(t) -> str:
    if t is None:
        return ""
    return f"{t:.1f}s" if t < 60 else f"{t / 60:.1f} min"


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
me = row["player_color"]
them = "black" if me == "white" else "white"
cls_by_ply = dict(zip(evals["ply"], evals["classification"])) if analysed else {}

if not analysed:
    st.write("")
    if st.button("Analyze this game with Stockfish", type="primary", icon=":material/bolt:"):
        bar = st.progress(0.0, text="Starting the engine")
        waiting = st.empty()
        try:
            engine.analyse(
                game_id, pgn_text,
                progress=lambda p: bar.progress(p, text=f"Analyzing positions ({p:.0%})"),
                on_wait=lambda: waiting.caption("Another game is being analyzed. Yours starts right after."),
            )
        except FileNotFoundError:
            st.error("Game analysis isn't available right now.")
            st.stop()
        except Exception as exc:
            st.error("The analysis stopped before it finished. Try again in a minute.")
            print(f"Analysis failed for {game_id}: {type(exc).__name__}: {exc}", flush=True)
            st.stop()
        st.rerun()
    ui.note("Takes 10 to 30 seconds for most games.")


def go_to(p):
    st.session_state.ply = max(0, min(total, p))


def badge(kind: str, size: int = 22) -> str:
    sym, colour, _, _ = MOVE_TYPES[kind]
    return (f'<span style="display:inline-flex;align-items:center;justify-content:center;width:{size}px;'
            f'height:{size}px;border-radius:50%;background:{colour};color:#fff;font-weight:700;'
            f'font-size:{int(size * 0.5)}px;line-height:1;flex:0 0 auto">{sym}</span>')


# ---------------------------------------------------------------- board helpers
def square_xy(square: int, flipped: bool):
    file, rank = chess.square_file(square), chess.square_rank(square)
    col = 7 - file if flipped else file
    row_ = rank if flipped else 7 - rank
    return MARGIN + col * SQUARE, MARGIN + row_ * SQUARE


def board_svg(ply: int, flipped: bool) -> str:
    pos = positions[ply]
    kwargs = dict(flipped=flipped, size=None, colors=BOARD_COLORS, coordinates=True)
    if pos.is_check():
        kwargs["check"] = pos.king(pos.turn)
    kind = cls_by_ply.get(ply) if ply else None
    if ply and kind:
        tint = MOVE_TYPES[kind][1] + "70"
        kwargs["fill"] = {moves[ply - 1].from_square: tint, moves[ply - 1].to_square: tint}
    elif ply:
        kwargs["lastmove"] = moves[ply - 1]
    if ply and kind in BAD:
        best_san = evals.iloc[ply - 1]["best_move"]
        try:
            best = positions[ply - 1].parse_san(best_san) if best_san else None
        except ValueError:
            best = None
        if best:
            kwargs["arrows"] = [chess.svg.Arrow(best.from_square, best.to_square, color="#4E7F59d0")]
    svg = chess.svg.board(pos, **kwargs)
    if ply and kind:
        sym, colour, _, _ = MOVE_TYPES[kind]
        x, y = square_xy(moves[ply - 1].to_square, flipped)
        cx, cy = x + SQUARE - 6, y + 6
        font = 11 if len(sym) == 1 else 9
        svg = svg.replace("</svg>", (
            f'<g><circle cx="{cx}" cy="{cy}" r="10" fill="{colour}" stroke="#ffffff" stroke-width="2"/>'
            f'<text x="{cx}" y="{cy}" fill="#ffffff" font-size="{font}" font-weight="700" text-anchor="middle" '
            f'dominant-baseline="central" font-family="Arial, Helvetica, sans-serif">{sym}</text></g></svg>'))
    return svg


def eval_text(cp: int) -> str:
    if abs(cp) >= engine.MATE_SCORE:
        return "White has a forced mate" if cp > 0 else "Black has a forced mate"
    if abs(cp) < 30:
        return "The position is equal"
    side = "White" if cp > 0 else "Black"
    return f"{side} is better by {abs(cp) / 100:.1f}"


def is_mine(p: int) -> bool:
    return (p % 2 == 1) == (me == "white")


marked = evals[evals["ply"].map(is_mine) & evals["classification"].isin(BAD)] if analysed else None
ply = st.session_state.ply
board_col, side_col = st.columns([5, 4], gap="large")

# ---------------------------------------------------------------- left: board, controls, graph
with board_col:
    flipped = me == "black"
    svg = board_svg(ply, flipped)
    cp = 0
    bar = ""
    if analysed:
        cp = 0 if ply == 0 else int(evals.iloc[ply - 1]["eval_cp"])
        white_share = engine.win_chance(cp)
        top, bottom = ("#F2F3EF", "#26303B") if flipped else ("#26303B", "#F2F3EF")
        top_pct = white_share if flipped else 100 - white_share
        bar = (f'<div style="flex:0 0 16px;align-self:stretch;display:flex;flex-direction:column;border-radius:3px;'
               f'overflow:hidden;border:1px solid rgba(128,128,128,0.35)" role="img" '
               f'aria-label="{eval_text(cp)}">'
               f'<div style="background:{top};height:{top_pct}%"></div>'
               f'<div style="background:{bottom};flex:1"></div></div>')
    st.markdown(f'<div class="cl-board" style="display:flex;gap:8px;max-width:560px">{bar}'
                f'<div style="flex:1;min-width:0">{svg}</div></div>', unsafe_allow_html=True)

    with st.container(horizontal=True, gap="small", key="board-nav"):
        st.button("", key="nav_start", on_click=go_to, args=(0,), width="stretch",
                  icon=":material/first_page:", help="Start")
        st.button("", key="nav_back", on_click=go_to, args=(ply - 1,), width="stretch",
                  icon=":material/chevron_left:", help="Back")
        st.button("", key="nav_next", on_click=go_to, args=(ply + 1,), width="stretch",
                  icon=":material/chevron_right:", help="Next")
        st.button("", key="nav_end", on_click=go_to, args=(total,), width="stretch",
                  icon=":material/last_page:", help="End")


# ---------------------------------------------------------------- right: move card and tabs
with side_col:
    if ply == 0:
        card = '<div style="font-weight:600;font-size:1.05rem">Starting position</div>'
    else:
        kind = cls_by_ply.get(ply)
        title = f'<span style="font-weight:650;font-size:1.15rem">{ui.esc(move_name(ply))}</span>'
        details = ["You" if is_mine(ply) else "Opponent"]
        if kind:
            details.append(f'<span style="color:{MOVE_TYPES[kind][1]};font-weight:650">{MOVE_TYPES[kind][2]}</span>')
        if spent[ply - 1] is not None:
            details.append(f"{clock_text(spent[ply - 1])} on the clock")
        best_line = ""
        if kind in BAD and evals.iloc[ply - 1]["best_move"]:
            best_line = f'<div style="margin-top:8px">Better was <b>{ui.esc(evals.iloc[ply - 1]["best_move"])}</b></div>'
        card = (f'<div style="display:flex;gap:12px;align-items:center">'
                f'{badge(kind, 34) if kind else ""}<div>{title}'
                f'<div style="opacity:.85">{", ".join(details)}</div></div></div>{best_line}')
    st.markdown(f'<div style="border:1px solid rgba(128,128,128,0.3);border-radius:6px;padding:12px 14px;'
                f'margin-bottom:0.5rem">{card}</div>', unsafe_allow_html=True)

    tab_names = ["Moves", "Your mistakes", "Summary"] if analysed else ["Moves"]
    tabs = st.tabs(tab_names)

    # Moves: one row per move number, like a scoresheet
    with tabs[0]:
        def move_label(p: int) -> str:
            label = sans[p - 1]
            kind = cls_by_ply.get(p)
            if kind in BAD or kind == "best":
                sym, _, _, md = MOVE_TYPES[kind]
                label += f" :{md}[{sym}]"
            return label

        with st.container(height=380, border=False, key="movelist"):
            for p in range(1, total + 1, 2):
                with st.container(horizontal=True, gap="small", vertical_alignment="center", key=f"mr{p}"):
                    st.markdown(f'<div style="width:2.2rem;opacity:.55;text-align:right">{(p + 1) // 2}.</div>',
                                unsafe_allow_html=True, width="content")
                    st.button(move_label(p), key=f"mv{p}", on_click=go_to, args=(p,), width="stretch",
                              type="primary" if p == ply else "tertiary")
                    if p + 1 <= total:
                        st.button(move_label(p + 1), key=f"mv{p + 1}", on_click=go_to, args=(p + 1,),
                                  width="stretch", type="primary" if p + 1 == ply else "tertiary")
                    else:
                        st.markdown("", width="stretch")
        result_header = game.headers.get("Result", "")
        if result_header and result_header != "*":
            st.caption(f"Result {result_header}")

    if analysed:
        # Mistakes: the costliest moves, as cards
        with tabs[1]:
            worst = marked.sort_values("win_chance_lost", ascending=False).head(5).sort_values("ply")
            if worst.empty:
                ui.note("No inaccuracies, mistakes or blunders in this game.")
            mover_sign = 1 if me == "white" else -1
            for km in worst.itertuples():
                sym, colour, label, _ = MOVE_TYPES[km.classification]
                before_cp = 0 if km.ply == 1 else int(evals.iloc[km.ply - 2]["eval_cp"])
                after_cp = int(evals.iloc[km.ply - 1]["eval_cp"])
                before = engine.win_chance(mover_sign * before_cp)
                after = engine.win_chance(mover_sign * after_cp)
                with st.container(border=True, horizontal=True, vertical_alignment="center",
                                  key=f"mistake-{km.ply}"):
                    st.markdown(
                        f'<div style="display:flex;gap:12px;align-items:center">{badge(km.classification, 30)}'
                        f'<div><div style="font-weight:650">{ui.esc(move_name(km.ply))}'
                        f' <span style="color:{colour};font-weight:600;font-size:.9rem">{label}</span></div>'
                        f'<div style="font-size:.9rem;opacity:.8">Better was <b>{ui.esc(km.best_move or "")}</b></div>'
                        f'<div style="font-size:.9rem;opacity:.8">Winning chances {before:.0f}% → {after:.0f}%</div>'
                        f'</div></div>',
                        unsafe_allow_html=True)
                    st.button("Show", key=f"kmb{km.ply}", on_click=go_to, args=(km.ply,), width="content",
                              icon=":material/arrow_forward:")

        # Summary: accuracy and move counts in a tight grid
        with tabs[2]:
            mine, theirs = engine.summary(evals, me), engine.summary(evals, them)
            cell = 'style="padding:6px 0"'
            rows = "".join(
                f'<div {cell} class="n">{mine[k]}</div>'
                f'<div {cell} class="m"><span class="in">{badge(k, 20)}<span>{MOVE_TYPES[k][2]}</span></span></div>'
                f'<div {cell} class="n">{theirs[k]}</div>'
                for k in MOVE_TYPES
            )
            st.markdown(
                '<style>.cl-grid{display:grid;grid-template-columns:4.5rem 1fr 4.5rem;align-items:center;'
                'max-width:380px;margin:0 auto}.cl-grid .n{text-align:center;font-weight:650}'
                '.cl-grid .m{display:flex;justify-content:center}'
                '.cl-grid .m>span.in{display:flex;gap:8px;align-items:center;width:8.5rem}'
                '.cl-grid .h{text-align:center;font-size:.85rem;opacity:.7}'
                '.cl-grid .big{text-align:center;font-size:1.7rem;font-weight:650}'
                '.cl-grid .rule{grid-column:1/-1;border-top:1px solid rgba(128,128,128,.25);margin:6px 0}</style>'
                '<div class="cl-grid">'
                '<div class="h">You</div><div></div><div class="h">Opponent</div>'
                f'<div class="big">{mine["accuracy"]:.0f}%</div><div class="h">'
                f'Accuracy</div><div class="big">{theirs["accuracy"]:.0f}%</div>'
                f'<div class="rule"></div>{rows}</div>',
                unsafe_allow_html=True,
            )

    # Keep the current move visible inside the scrolling list. A new container key per move
    # remounts the element, which is what makes Streamlit run the script again.
    st.container(key=f"scroll_{game_id}_{ply}", height=1, border=False).html(f"""<script>
      (function go(n) {{
        const doc = window.parent.document;
        const box = doc.querySelector('.st-key-movelist');
        const sel = box && box.querySelector('[data-testid="stBaseButton-primary"]');
        if (sel) {{
          const b = box.getBoundingClientRect(), r = sel.getBoundingClientRect();
          if (r.top < b.top || r.bottom > b.bottom) box.scrollTop += (r.top - b.top) - b.height / 2;
          return;
        }}
        if (n > 0) setTimeout(() => go(n - 1), 200);
      }})({10 if ply else 0}); // ply {ply}
    </script>""", unsafe_allow_javascript=True)

# ---------------------------------------------------------------- winning chances across the game
if analysed:
    sign = 1 if me == "white" else -1
    chances = [50.0] + [engine.win_chance(sign * e) for e in evals["eval_cp"]]
    fig = go.Figure(go.Scatter(
        x=list(range(total + 1)), y=chances, mode="lines", line=dict(color=ui.WIN, width=2),
        fill="tozeroy", fillcolor="rgba(78,127,89,0.12)",
        customdata=["Start"] + [move_name(p) for p in range(1, total + 1)],
        hovertemplate="%{customdata}: %{y:.0f}% winning chances<extra></extra>",
    ))
    if not marked.empty:
        fig.add_trace(go.Scatter(
            x=marked["ply"], y=[chances[p] for p in marked["ply"]], mode="markers",
            marker=dict(size=9, color=[MOVE_TYPES[c][1] for c in marked["classification"]],
                        line=dict(width=1.5, color="white")),
            customdata=[[move_name(p), MOVE_TYPES[c][2]] for p, c in zip(marked["ply"], marked["classification"])],
            hovertemplate="%{customdata[0]}: %{customdata[1]}<extra></extra>",
        ))
    ui.reference_line(fig, 50)
    fig.add_vline(x=ply, line_color="rgba(128,128,128,0.7)", line_width=1.5)
    ui.style(fig, height=200)
    fig.update_layout(margin=dict(l=4, r=4, t=8, b=4))
    fig.update_yaxes(range=[0, 100], tickvals=[0, 50, 100], ticktext=["0%", "50%", "100%"])
    fig.update_xaxes(showticklabels=False)
    ui.section("Your winning chances", f"{eval_text(cp)} after the current move.")
    ui.show(fig)

