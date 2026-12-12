"""
Stockfish analysis.

One engine process is shared by the whole app and guarded by a lock, so two
visitors analysing at once queue up instead of fighting over the CPU.
Results are stored per game, so each game is only analysed once for everyone.

Accuracy and win chances follow Lichess's published formulas:
https://lichess.org/page/accuracy
"""
import io
import math
import os
import shutil
import threading

import chess
import chess.engine
import chess.pgn
import pandas as pd

from chesslens import db

MATE_SCORE = 10000
LIMIT = chess.engine.Limit(depth=16, time=0.25)

_engine = None
_engine_lock = threading.Lock()


def stockfish_path() -> str:
    for candidate in (shutil.which("stockfish"), "/usr/games/stockfish",
                      str(db.ROOT / "bin" / "stockfish"), str(db.ROOT / "bin" / "stockfish.exe")):
        if candidate and os.path.exists(candidate):
            return candidate
    raise FileNotFoundError("Stockfish isn't installed. See the README for setup.")


def _get_engine():
    global _engine
    if _engine is None:
        _engine = chess.engine.SimpleEngine.popen_uci(stockfish_path())
        _engine.configure({"Threads": 1, "Hash": 64})
    return _engine


def _reset_engine():
    global _engine
    try:
        if _engine:
            _engine.quit()
    except Exception:
        pass
    _engine = None


def ensure_table() -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS move_evaluations (
            game_id TEXT,
            ply INT,
            san TEXT,
            eval_cp INT,
            best_move TEXT,
            win_chance_lost DOUBLE,
            accuracy DOUBLE,
            classification TEXT,
            analysed_at TIMESTAMP
        )
    """)


def win_chance(cp: float) -> float:
    """Centipawns (from one side's view) to that side's winning chances, 0 to 100."""
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def move_accuracy(chance_lost: float) -> float:
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * chance_lost) - 3.1669))


def classify(chance_lost: float, is_best: bool) -> str:
    if is_best:
        return "best"
    if chance_lost <= 2:
        return "excellent"
    if chance_lost <= 5:
        return "good"
    if chance_lost <= 10:
        return "inaccuracy"
    if chance_lost <= 20:
        return "mistake"
    return "blunder"


def cached(game_id: str) -> pd.DataFrame:
    try:
        return db.query("SELECT * FROM move_evaluations WHERE game_id = ? ORDER BY ply", [game_id])
    except Exception:
        return pd.DataFrame()


def _evaluate(engine, board: chess.Board):
    """Return (white-POV centipawns, best move) for a position."""
    if board.is_checkmate():
        return (-MATE_SCORE if board.turn == chess.WHITE else MATE_SCORE), None
    if board.is_game_over():
        return 0, None
    info = engine.analyse(board, LIMIT)
    score = info["score"].white().score(mate_score=MATE_SCORE)
    pv = info.get("pv") or [None]
    return score, pv[0]


def analyse(game_id: str, pgn_text: str, progress=None, on_wait=None) -> pd.DataFrame:
    """Analyse a game, store it and return one row per move (ply)."""
    ensure_table()
    existing = cached(game_id)
    if not existing.empty:
        return existing

    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        return pd.DataFrame()
    moves = list(game.mainline_moves())
    if not moves:
        return pd.DataFrame()

    if not _engine_lock.acquire(blocking=False):
        if on_wait:
            on_wait()
        _engine_lock.acquire()
    try:
        existing = cached(game_id)  # someone may have analysed it while we waited
        if not existing.empty:
            return existing
        board = game.board()
        evals, bests = [], []
        for i in range(len(moves) + 1):
            try:
                score, best = _evaluate(_get_engine(), board)
            except (chess.engine.EngineError, chess.engine.EngineTerminatedError):
                _reset_engine()
                score, best = _evaluate(_get_engine(), board)
            evals.append(score)
            bests.append(best)
            if i < len(moves):
                board.push(moves[i])
            if progress:
                progress((i + 1) / (len(moves) + 1))
    finally:
        _engine_lock.release()

    board = game.board()
    rows = []
    for i, move in enumerate(moves):
        sign = 1 if board.turn == chess.WHITE else -1
        before = win_chance(sign * evals[i])
        after = win_chance(sign * evals[i + 1])
        lost = max(0.0, before - after)
        best = bests[i]
        rows.append({
            "game_id": game_id,
            "ply": i + 1,
            "san": board.san(move),
            "eval_cp": int(evals[i + 1]),
            "best_move": board.san(best) if best else None,
            "win_chance_lost": round(lost, 2),
            "accuracy": round(move_accuracy(lost), 2),
            "classification": classify(lost, best == move),
        })
        board.push(move)

    df = pd.DataFrame(rows)
    with db.connect() as conn:
        conn.register("incoming", df)
        conn.execute("DELETE FROM move_evaluations WHERE game_id = ?", [game_id])
        conn.execute("""
            INSERT INTO move_evaluations
            SELECT game_id, ply, san, eval_cp, best_move, win_chance_lost, accuracy, classification, now()
            FROM incoming
        """)
        conn.unregister("incoming")
    return cached(game_id)


def summary(evals: pd.DataFrame, color: str) -> dict:
    """Accuracy and move counts for one side. White plays the odd plies."""
    side = evals[evals["ply"] % 2 == (1 if color == "white" else 0)]
    counts = side["classification"].value_counts()
    return {
        "accuracy": float(side["accuracy"].mean()) if len(side) else 0.0,
        **{c: int(counts.get(c, 0)) for c in ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")},
    }
