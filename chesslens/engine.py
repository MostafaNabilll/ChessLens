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

import subprocess

import chess
import chess.pgn
import pandas as pd

from chesslens import db

MATE_SCORE = 10000
DEPTH = 16
MOVETIME_MS = 250

_engine = None
_engine_lock = threading.Lock()


class EngineError(RuntimeError):
    pass


class Stockfish:
    """Minimal UCI driver over a plain subprocess.

    python-chess's engine module runs on asyncio, and on Windows Streamlit's event
    loop policy can't start subprocesses that way. Plain pipes work everywhere.
    """

    def __init__(self, path: str):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1, creationflags=flags,
        )
        self._send("uci")
        self._wait_for("uciok")
        self._send("setoption name Threads value 1")
        self._send("setoption name Hash value 64")
        self._send("isready")
        self._wait_for("readyok")

    def _send(self, line: str):
        try:
            self.proc.stdin.write(line + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise EngineError("Stockfish stopped responding") from exc

    def _wait_for(self, token: str) -> list:
        lines = []
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise EngineError("Stockfish closed unexpectedly")
            line = line.strip()
            lines.append(line)
            if line.startswith(token):
                return lines

    def analyse(self, board: chess.Board):
        """Return (centipawns from the side to move's view, best move or None)."""
        self._send(f"position fen {board.fen()}")
        self._send(f"go depth {DEPTH} movetime {MOVETIME_MS}")
        score = None
        lines = self._wait_for("bestmove")
        for line in lines:
            if not line.startswith("info") or " score " not in line:
                continue
            parts = line.split()
            i = parts.index("score")
            kind, value = parts[i + 1], int(parts[i + 2])
            if "lowerbound" in parts or "upperbound" in parts:
                continue
            score = value if kind == "cp" else (MATE_SCORE if value > 0 else -MATE_SCORE)
        best_token = lines[-1].split()[1] if len(lines[-1].split()) > 1 else "(none)"
        best = None if best_token == "(none)" else chess.Move.from_uci(best_token)
        return (score or 0), best

    def quit(self):
        try:
            self._send("quit")
            self.proc.wait(timeout=2)
        except Exception:
            self.proc.kill()


def stockfish_path() -> str:
    for candidate in (shutil.which("stockfish"), "/usr/games/stockfish",
                      str(db.ROOT / "bin" / "stockfish"), str(db.ROOT / "bin" / "stockfish.exe")):
        if candidate and os.path.exists(candidate):
            return candidate
    raise FileNotFoundError("Stockfish isn't installed. See the README for setup.")


def _get_engine():
    global _engine
    if _engine is None or _engine.proc.poll() is not None:
        _engine = Stockfish(stockfish_path())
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
    score, best = engine.analyse(board)
    if board.turn == chess.BLACK:
        score = -score  # Stockfish reports from the side to move; store White's view
    return score, best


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
            except EngineError:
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
