"""Numbers for the shareable year card.

Every card shows the same fields, and each one exists for any player with enough games:
piece and nickname, games played, days played, peak rating, best opening with white
and with black, plus a calendar of the period.
"""
from dataclasses import dataclass, field

import pandas as pd

MIN_GAMES = 10
TIME_CLASSES = ["bullet", "blitz", "rapid", "daily"]
PIECE_BY_CLASS = {"bullet": "Knight", "blitz": "Bishop", "rapid": "Rook", "daily": "King"}
OPENING_ENDS = {"Defense", "Defence", "Game", "Gambit", "Opening", "Attack", "System"}
POSSESSIVES = {"Queens": "Queen's", "Kings": "King's", "Birds": "Bird's", "Owens": "Owen's",
               "Alekhines": "Alekhine's", "Philidors": "Philidor's", "Petrovs": "Petrov's"}
WEEKS = 53
MIN_OPENING_GAMES = 5  # an opening needs this many games with a colour to count as "best"
MIN_OPENING_SHARE = 0.05  # ...and at least this share of that colour's games, so a side line never wins


@dataclass
class Period:
    start: pd.Timestamp  # first day, inclusive
    end: pd.Timestamp  # last day, inclusive (can be in the future)
    label: str


@dataclass
class BestOpening:
    name: str | None  # None when the player has no games with this colour
    games: int
    win_rate: float | None  # None when no opening has MIN_OPENING_GAMES games: then it is the most played one


@dataclass
class CardStats:
    period: Period
    piece: str
    nickname: str
    games: int
    days_played: int
    days_possible: int
    main_class: str
    main_share: float
    peak_rating: int | None
    best_white: "BestOpening"
    best_black: "BestOpening"
    calendar: list = field(default_factory=list)  # 7 x WEEKS cells, column by column: None outside the period, -1 not yet or before joining, else level 0-4


def period_for(today: pd.Timestamp) -> Period:
    """The calendar year in December and January, otherwise the last 12 months."""
    today = pd.Timestamp(today).normalize()
    if today.month in (12, 1):
        year = today.year if today.month == 12 else today.year - 1
        return Period(pd.Timestamp(year, 1, 1), pd.Timestamp(year, 12, 31), f"My {year} in chess")
    return Period(today - pd.Timedelta(days=364), today, "My last 12 months in chess")


def short_opening(family: str) -> str:
    """'Sicilian Defense Najdorf Variation' becomes 'Sicilian Defense'."""
    words = [POSSESSIVES.get(w, w) for w in str(family).replace("Caro Kann", "Caro-Kann").split()]
    for i, w in enumerate(words):
        if w in OPENING_ENDS:
            return " ".join(words[: i + 1])
    return " ".join(words[:3])


def nickname(games: pd.DataFrame, main_class: str, piece: str) -> str:
    if piece == "King":
        return "Patient"
    hours = games["when"].dt.hour
    parts = pd.cut(hours, [0, 6, 12, 18, 24], right=False,
                   labels=["Night-owl", "Early-bird", "Lunch-break", "Prime-time"])
    share = parts.value_counts(normalize=True)
    if share.max() >= 0.4:
        return str(share.idxmax())
    if (games["when"].dt.dayofweek >= 5).mean() >= 0.5:
        return "Weekend Warrior"
    return "Everyday"


def wilson_lower(wins: float, games: float, z: float = 1.96) -> float:
    """Lowest win rate we can be 95% sure of. Few games pull it down, so a lucky 3 out of 3
    ranks below 600 wins out of 1,000."""
    if games == 0:
        return 0.0
    p = wins / games
    centre = p + z * z / (2 * games)
    margin = z * ((p * (1 - p) + z * z / (4 * games)) / games) ** 0.5
    return (centre - margin) / (1 + z * z / games)


def best_opening(games: pd.DataFrame, color: str) -> BestOpening:
    """The opening with this colour whose win rate is highest once sample size is accounted for
    (Wilson lower bound), among openings played at least MIN_OPENING_GAMES times and
    MIN_OPENING_SHARE of the games with that colour.
    Without one, the most played opening with this colour."""
    g = games[(games["player_color"] == color) & games["opening_family"].notna()]
    if g.empty:
        return BestOpening(None, 0, None)
    by = (g.assign(opening=g["opening_family"].map(short_opening), won=g["result"].eq("win"))
            .groupby("opening")["won"].agg(["size", "sum", "mean"]))
    enough = by[by["size"] >= max(MIN_OPENING_GAMES, MIN_OPENING_SHARE * len(g))].copy()
    if enough.empty:
        top = by.sort_values("size", ascending=False).index[0]
        return BestOpening(top, int(by.loc[top, "size"]), None)
    enough["score"] = [wilson_lower(w, n) for w, n in zip(enough["sum"], enough["size"])]
    top = enough.sort_values(["score", "size"], ascending=False).index[0]
    return BestOpening(top, int(enough.loc[top, "size"]), float(enough.loc[top, "mean"]))


def calendar(per_day: pd.Series, period: Period, first_day: pd.Timestamp, today: pd.Timestamp) -> list:
    """53 weeks of cells, Monday first. None means outside the period, before the first game or in the future."""
    last_monday = period.end - pd.Timedelta(days=int(period.end.dayofweek))
    grid_start = last_monday - pd.Timedelta(weeks=WEEKS - 1)
    counts = per_day[per_day > 0]
    cuts = counts.quantile([0.25, 0.5, 0.75]).tolist() if len(counts) else [1, 1, 1]
    cells = []
    for i in range(WEEKS * 7):
        day = grid_start + pd.Timedelta(days=i)
        if day < period.start or day > period.end:
            cells.append(None)
            continue
        if day > today or day < first_day:
            cells.append(-1)
            continue
        n = int(per_day.get(day, 0))
        cells.append(0 if n == 0 else 1 + sum(n > c for c in cuts))
    return cells


def card_stats(games: pd.DataFrame, today: pd.Timestamp) -> CardStats | None:
    """`games` needs `when` (local, naive), `time_class`, `player_rating`, `player_color`, `result`
    and `opening_family`.
    Returns None when the period holds fewer than MIN_GAMES games."""
    today = pd.Timestamp(today).normalize()
    period = period_for(today)
    all_days = games["when"].dt.normalize()
    first_day = all_days.min() if len(games) else today
    g = games[(all_days >= period.start) & (all_days <= period.end) & games["time_class"].isin(TIME_CLASSES)].copy()
    if len(g) < MIN_GAMES:
        return None
    g["day"] = g["when"].dt.normalize()

    shares = g["time_class"].value_counts(normalize=True)
    main_class = str(shares.idxmax())
    piece = PIECE_BY_CLASS[main_class] if shares.max() > 0.5 else "Queen"

    per_day = g.groupby("day").size()
    days_possible = (min(today, period.end) - max(period.start, first_day)).days + 1

    ratings = pd.to_numeric(g.loc[g["time_class"] == main_class, "player_rating"], errors="coerce").dropna()

    return CardStats(
        period=period,
        piece=piece,
        nickname=nickname(g, main_class, piece),
        games=len(g),
        days_played=len(per_day),
        days_possible=max(days_possible, len(per_day)),
        main_class=main_class,
        main_share=float(shares.max()),
        peak_rating=int(ratings.max()) if len(ratings) else None,
        best_white=best_opening(g, "white"),
        best_black=best_opening(g, "black"),
        calendar=calendar(per_day, period, first_day, today),
    )
