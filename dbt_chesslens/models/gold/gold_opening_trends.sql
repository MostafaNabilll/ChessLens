-- Monthly results per opening and colour, compared with the previous month the opening hit 5+ games.
WITH monthly AS (
    SELECT
        username,
        COALESCE(opening_family, 'Unknown') AS opening_family,
        time_class,
        player_color,
        date_trunc('month', end_at) AS month,
        COUNT(*) AS games_played,
        AVG(CASE WHEN result = 'win' THEN 1 ELSE 0 END) AS win_rate,
        AVG(opponent_rating) AS avg_opponent_rating
    FROM {{ ref('silver_games') }}
    GROUP BY 1, 2, 3, 4, 5
    HAVING COUNT(*) >= 5
),

with_prev AS (
    SELECT
        *,
        LAG(win_rate) OVER (PARTITION BY username, opening_family, time_class, player_color ORDER BY month) AS prev_month_win_rate
    FROM monthly
)

SELECT
    *,
    CASE
        WHEN prev_month_win_rate IS NULL THEN 'new'
        WHEN win_rate > prev_month_win_rate + 0.05 THEN 'improving'
        WHEN win_rate < prev_month_win_rate - 0.05 THEN 'declining'
        ELSE 'stable'
    END AS trend
FROM with_prev
