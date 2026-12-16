"""The first sync of a huge account stops at MAX_GAMES; later syncs stay incremental."""
import importlib

import pytest


@pytest.fixture
def ingest(tmp_path, monkeypatch):
    monkeypatch.setenv("CHESSLENS_DB_PATH", str(tmp_path / "chesslens.duckdb"))
    monkeypatch.delenv("MOTHERDUCK_TOKEN", raising=False)
    import chesslens.db as db
    import chesslens.ingest as ingest
    importlib.reload(db)
    importlib.reload(ingest)
    monkeypatch.setattr(ingest, "MAX_GAMES", 25)
    monkeypatch.setattr(ingest.time, "sleep", lambda s: None)
    return ingest


def fake_api(ingest, monkeypatch, months, per_month=10):
    archives = [f"https://api.chess.com/pub/player/big/games/2026/{m:02d}" for m in months]
    fetched = []

    def get(url):
        fetched.append(ingest.archive_key(url))
        return {"games": [{"url": f"{url}/g{i}"} for i in range(per_month)]}

    monkeypatch.setattr(ingest, "get_archives", lambda u: archives)
    monkeypatch.setattr(ingest, "_get", get)
    return fetched


def test_first_sync_stops_at_the_cap_and_keeps_the_newest_months(ingest, monkeypatch):
    fetched = fake_api(ingest, monkeypatch, months=range(1, 11))
    added = ingest.sync("big")
    assert fetched == ["2026/10", "2026/09", "2026/08"]  # 30 games >= 25, newest first
    assert added == 30
    assert ingest.was_capped("big")
    assert ingest.latest_archive("big") == "2026/10"


def test_later_sync_only_fetches_new_months_and_stays_capped(ingest, monkeypatch):
    fake_api(ingest, monkeypatch, months=range(1, 11))
    ingest.sync("big")
    fetched = fake_api(ingest, monkeypatch, months=range(1, 12))
    ingest.sync("big")
    assert fetched == ["2026/10", "2026/11"]
    assert ingest.was_capped("big")


def test_small_account_is_not_capped(ingest, monkeypatch):
    fetched = fake_api(ingest, monkeypatch, months=[1, 2], per_month=5)
    ingest.sync("small")
    assert fetched == ["2026/02", "2026/01"]
    assert not ingest.was_capped("small")



def test_player_saved_before_cap_column_syncs(ingest, tmp_path, monkeypatch):
    """A players row from before the capped column existed has NULL there; a later sync must not crash on it."""
    import duckdb
    con = duckdb.connect(str(tmp_path / "chesslens.duckdb"))
    con.execute("CREATE TABLE players (username TEXT, latest_archive TEXT, last_synced_at TIMESTAMP)")
    con.execute("INSERT INTO players VALUES ('big', '2026/02', now())")
    con.close()
    fetched = fake_api(ingest, monkeypatch, months=[1, 2, 3])
    ingest.sync("big")
    assert fetched == ["2026/02", "2026/03"]
    assert ingest.was_capped("big") is False
