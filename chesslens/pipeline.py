"""
Background sync jobs.

Each player's sync runs in its own thread, so a long backfill keeps going even if
the visitor refreshes or their connection drops. The page just polls the job.
Only the dbt step is serialized: one dbt process at a time per app instance.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import traceback
import time
from dataclasses import dataclass, field

from chesslens import db, ingest

DBT_PROJECT = str(db.ROOT / "dbt_chesslens")
STALE_AFTER = 15 * 60  # a job silent for this long is treated as dead


@dataclass
class Job:
    username: str
    state: str = "queued"  # queued | downloading | building | done | error
    done: int = 0
    total: int = 0
    label: str = "Waiting for a free slot"
    added: int = 0
    error: str = ""
    started: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)

    @property
    def running(self) -> bool:
        return self.state in ("queued", "downloading", "building") and time.time() - self.updated < STALE_AFTER


_jobs: dict[str, Job] = {}
_jobs_lock = threading.Lock()
_dbt_lock = threading.Lock()
# chess.com throttles parallel downloads, so only a few players download at once
_download_slots = threading.BoundedSemaphore(int(os.getenv("CHESSLENS_PARALLEL_SYNCS", "3")))


def get_job(username: str):
    return _jobs.get(ingest.normalize(username))


def start_sync(username: str) -> Job:
    username = ingest.normalize(username)
    with _jobs_lock:
        job = _jobs.get(username)
        if job and job.running:
            return job
        job = Job(username)
        _jobs[username] = job
    threading.Thread(target=_run, args=(job,), daemon=True, name=f"sync-{username}").start()
    return job


def _run(job: Job) -> None:
    def progress(done, total, label):
        job.done, job.total, job.updated = done, total, time.time()
        if label:
            job.label = f"Downloading {label}"

    try:
        with _download_slots:
            job.state, job.label, job.updated = "downloading", "Looking up monthly archives", time.time()
            job.added = ingest.sync(job.username, progress=progress)
        if needs_build(job.username):
            job.state, job.label, job.updated = "building", "Building your stats", time.time()
            with _dbt_lock:
                run_dbt(job.username)
        job.state, job.updated = "done", time.time()
    except ingest.PlayerNotFound:
        job.state, job.error = "error", f"chess.com has no player called {job.username}."
    except Exception as exc:  # surfaced to the page, which offers a retry
        traceback.print_exc()  # shows up in the Streamlit Cloud logs
        job.state, job.error = "error", str(exc)[-2000:]
    job.updated = time.time()


def needs_build(username: str) -> bool:
    """True when stored games are missing from silver: new games, or an earlier dbt run that failed.
    A returning player with nothing new skips dbt entirely."""
    if not db.relation_exists("main_silver", "silver_games"):
        return True
    df = db.query("""
        SELECT EXISTS (
            SELECT 1 FROM raw_games r
            WHERE r.username = ?
              AND json_extract_string(r.game_json, '$.rules') = 'chess'
              AND NOT EXISTS (SELECT 1 FROM main_silver.silver_games s
                              WHERE s.username = r.username AND s.game_url = r.game_url)
        ) AS pending
    """, [ingest.normalize(username)])
    return bool(df["pending"].iloc[0])


def dbt_executable() -> str:
    return shutil.which("dbt") or os.path.join(os.path.dirname(sys.executable), "dbt")


GOLD_MODELS = sorted(p.stem for p in (db.ROOT / "dbt_chesslens" / "models" / "gold").glob("*.sql"))


def models_hash() -> str:
    """Fingerprint of every model's SQL, so a deploy that changes a model triggers a rebuild."""
    digest = hashlib.sha256()
    root = db.ROOT / "dbt_chesslens"
    for path in sorted([root / "dbt_project.yml", *(root / "models").rglob("*.sql")]):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def _built_hash():
    try:
        df = db.query("SELECT models_hash FROM chesslens_meta LIMIT 1")
        return None if df.empty else df["models_hash"].iloc[0]
    except Exception:
        return None


def _save_built_hash(value: str) -> None:
    with db.connect() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS chesslens_meta (models_hash TEXT)")
        conn.execute("DELETE FROM chesslens_meta")
        conn.execute("INSERT INTO chesslens_meta VALUES (?)", [value])


def models_ready() -> bool:
    """True once silver exists and every gold model exists as a view."""
    if not db.relation_exists("main_silver", "silver_games"):
        return False
    return all(db.relation_type("main_gold", m) == "VIEW" for m in GOLD_MODELS)


def models_current() -> bool:
    return models_ready() and _built_hash() == models_hash()


def ensure_models() -> None:
    """Build anything missing or changed since the last deploy. Cheap when nothing is."""
    if not models_current():
        with _dbt_lock:
            if not models_current():
                run_dbt()


def run_dbt(username=None) -> None:
    """Build silver for one player, or everything if the models don't exist yet.

    Gold models are views, so adding a player never rebuilds anyone else's stats.
    """
    if models_ready() and username:
        args = ["run", "--select", "silver_games", "--vars", json.dumps({"username": username})]
    else:
        args = ["run"]
    for attempt in range(10):
        result = subprocess.run(
            [dbt_executable(), *args, "--project-dir", DBT_PROJECT, "--profiles-dir", DBT_PROJECT],
            capture_output=True, text=True, cwd=DBT_PROJECT, env=os.environ.copy(),
        )
        if result.returncode == 0:
            if args == ["run"]:
                _save_built_hash(models_hash())
            return
        # A local DuckDB file allows one process at a time; a page read can briefly hold it
        if "Could not set lock" not in result.stdout + result.stderr:
            break
        time.sleep(1.5)
    raise RuntimeError(f"dbt failed:\n{result.stdout[-1500:]}\n{result.stderr[-500:]}")


def has_games(username: str) -> bool:
    try:
        df = db.query(
            "SELECT count(*) AS n FROM main_silver.silver_games WHERE username = ?",
            [ingest.normalize(username)],
        )
    except Exception:
        return False
    return int(df["n"].iloc[0]) > 0
