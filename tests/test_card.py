"""Edge cases for the year card: every player with enough games gets a complete card."""
import numpy as np
import pandas as pd
import pytest

from chesslens.card import MIN_GAMES, best_opening, card_stats, period_for, short_opening
from chesslens.card_render import render

TODAY = pd.Timestamp("2026-12-12")
RNG = np.random.default_rng(7)


def make_games(n, time_classes=("blitz",), start="2026-01-01", end="2026-12-11", hours=range(24),
               ratings=True, openings=("Italian Game Two Knights",), weekdays=range(7)):
    days = pd.date_range(start, end)
    days = days[days.dayofweek.isin(list(weekdays))]
    when = pd.to_datetime(RNG.choice(days, n)) + pd.to_timedelta(RNG.choice(list(hours), n), unit="h")
    return pd.DataFrame({
        "when": when,
        "time_class": RNG.choice(list(time_classes), n),
        "player_rating": RNG.integers(800, 1800, n) if ratings else [None] * n,
        "opening_family": RNG.choice(list(openings), n),
        "player_color": RNG.choice(["white", "black"], n),
        "result": RNG.choice(["win", "loss", "draw"], n, p=[0.5, 0.45, 0.05]),
    })


def check_renders(stats, name="player"):
    png = render(stats, name)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_too_few_games_gives_no_card():
    assert card_stats(make_games(MIN_GAMES - 1), TODAY) is None
    assert card_stats(make_games(MIN_GAMES), TODAY) is not None


def test_typical_blitz_player():
    s = card_stats(make_games(1200, hours=range(18, 24)), TODAY)
    assert (s.piece, s.nickname) == ("Bishop", "Prime-time")
    assert s.days_played <= s.days_possible
    assert s.best_white.name and s.best_black.name
    check_renders(s)


def test_grinder_with_huge_numbers_and_long_name():
    s = card_stats(make_games(25_000, time_classes=("bullet",), hours=range(0, 6)), TODAY)
    assert (s.piece, s.nickname) == ("Knight", "Night-owl")
    check_renders(s, "the_never_sleeping_grinder")


def test_daily_only_player_is_patient_king():
    s = card_stats(make_games(96, time_classes=("daily",)), TODAY)
    assert (s.piece, s.nickname, s.main_class) == ("King", "Patient", "daily")
    check_renders(s)


def test_mixed_time_controls_give_queen_and_weekend_nickname():
    games = make_games(40, time_classes=("bullet", "blitz", "rapid"), weekdays=(5, 6))
    s = card_stats(games, TODAY)
    assert s.piece == "Queen"
    assert s.nickname in {"Weekend Warrior", "Night-owl", "Early-bird", "Lunch-break", "Prime-time"}
    check_renders(s)


def test_newcomer_days_are_counted_from_first_game():
    games = make_games(23, time_classes=("rapid",), start="2026-10-12")
    s = card_stats(games, TODAY)
    assert s.days_possible == (TODAY - games["when"].min().normalize()).days + 1
    assert set(s.calendar[: 7 * 30]) <= {None, -1}  # nothing counted before they joined
    check_renders(s, "first_moves")


def test_unrated_games_show_unrated():
    s = card_stats(make_games(30, ratings=False), TODAY)
    assert s.peak_rating is None
    check_renders(s)


def test_older_games_are_ignored():
    games = pd.concat([make_games(500, start="2024-01-01", end="2025-12-31"), make_games(5)])
    assert card_stats(games, TODAY) is None


def test_period_switches_outside_december_and_january():
    assert period_for(pd.Timestamp("2026-12-12")).label == "My 2026 in chess"
    assert period_for(pd.Timestamp("2027-01-20")).label == "My 2026 in chess"
    assert period_for(pd.Timestamp("2026-06-01")).label == "My last 12 months in chess"


def test_best_opening_needs_enough_games():
    g = pd.DataFrame({
        "player_color": ["white"] * 7,
        "opening_family": ["Italian Game"] * 5 + ["French Defense"] * 2,
        "result": ["win", "win", "win", "loss", "loss", "win", "win"],
    })
    best = best_opening(g, "white")
    assert (best.name, best.games, best.win_rate) == ("Italian Game", 5, 0.6)  # French is 100% but only 2 games


def test_best_opening_prefers_a_big_sample_over_a_lucky_small_one():
    g = pd.DataFrame({
        "player_color": ["white"] * 1060,
        "opening_family": ["Italian Game"] * 1000 + ["Kings Gambit"] * 20 + ["London System"] * 40,
        "result": ["win"] * 600 + ["loss"] * 400 + ["win"] * 20 + ["win"] * 30 + ["loss"] * 10,
    })
    best = best_opening(g, "white")
    # The 20/20 and 30/40 lines are each under 5% of white games, so neither counts as "best"
    assert (best.name, best.games) == ("Italian Game", 1000)


def test_best_opening_falls_back_to_most_played():
    g = pd.DataFrame({"player_color": ["black"] * 3, "opening_family": ["Caro Kann Defense"] * 2 + ["French Defense"],
                      "result": ["loss", "loss", "win"]})
    best = best_opening(g, "black")
    assert (best.name, best.games, best.win_rate) == ("Caro-Kann Defense", 2, None)
    assert best_opening(g, "white").name is None


@pytest.mark.parametrize("family,expected", [
    ("Sicilian Defense Najdorf Variation", "Sicilian Defense"),
    ("Queens Gambit Declined", "Queen's Gambit"),
    ("Italian Game Two Knights", "Italian Game"),
    ("Scandinavian", "Scandinavian"),
    ("Caro Kann Defense Advance", "Caro-Kann Defense"),
])
def test_short_opening(family, expected):
    assert short_opening(family) == expected
