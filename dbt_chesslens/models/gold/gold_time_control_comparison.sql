-- One row per player and time control: volume, results, ratings, favourite opening.
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY username, time_class ORDER BY end_at DESC) AS recency
    FROM {{ ref('silver_games') }}
),

openings AS (
    SELECT
        username, time_class, opening_family,
        ROW_NUMBER() OVER (PARTITION BY username, time_class ORDER BY COUNT(*) DESC, opening_family) AS rn
    FROM {{ ref('silver_games') }}
    WHERE opening_family IS NOT NULL
    GROUP BY 1, 2, 3
)

SELECT
    r.username,
    r.time_class,
    COUNT(*) AS total_games,
    AVG(CASE WHEN r.result = 'win' THEN 1 ELSE 0 END) AS win_rate,
    AVG(CASE WHEN r.result = 'draw' THEN 1 ELSE 0 END) AS draw_rate,
    AVG(CASE WHEN r.result = 'loss' THEN 1 ELSE 0 END) AS loss_rate,
    AVG(CASE WHEN r.result_type = 'timeout' THEN 1 ELSE 0 END) AS timeout_loss_rate,
    MAX(r.player_rating) AS peak_rating,
    MAX(CASE WHEN r.recency = 1 THEN r.player_rating END) AS current_rating,
    MAX(r.end_at) AS last_played_at,
    ANY_VALUE(o.opening_family) AS most_played_opening
FROM ranked r
LEFT JOIN openings o
    ON r.username = o.username AND r.time_class = o.time_class AND o.rn = 1
GROUP BY 1, 2
