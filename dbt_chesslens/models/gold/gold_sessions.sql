-- Sessions: games in the same time control with less than 30 minutes between them.
-- rating_start is the rating *before* the first game, so the first game's change counts.
WITH ordered AS (
    SELECT
        *,
        LAG(end_at) OVER w AS prev_end_at,
        LAG(player_rating) OVER w AS prev_rating
    FROM {{ ref('silver_games') }}
    WHERE time_class != 'daily'
    WINDOW w AS (PARTITION BY username, time_class ORDER BY end_at)
),

numbered AS (
    SELECT
        *,
        SUM(CASE WHEN prev_end_at IS NULL OR end_at - prev_end_at > INTERVAL 30 MINUTE THEN 1 ELSE 0 END)
            OVER (PARTITION BY username, time_class ORDER BY end_at ROWS UNBOUNDED PRECEDING) AS session_id
    FROM ordered
)

SELECT
    username,
    time_class,
    session_id,
    MIN(end_at) AS session_start,
    MAX(end_at) AS session_end,
    COUNT(*) AS games_played,
    SUM(CASE WHEN result = 'win' THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN result = 'loss' THEN 1 ELSE 0 END) AS losses,
    SUM(CASE WHEN result = 'draw' THEN 1 ELSE 0 END) AS draws,
    -- The player's very first game has no earlier rating, so it falls back to its own
    ARG_MIN(COALESCE(prev_rating, player_rating), end_at) AS rating_start,
    ARG_MAX(player_rating, end_at) AS rating_end,
    ARG_MAX(player_rating, end_at) - ARG_MIN(COALESCE(prev_rating, player_rating), end_at) AS rating_delta
FROM numbered
GROUP BY 1, 2, 3
