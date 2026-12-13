-- All-time results per opening, colour and time control.
SELECT
    username,
    time_class,
    player_color,
    COALESCE(opening_family, 'Unknown') AS opening_family,
    COUNT(*) AS games_played,
    SUM(CASE WHEN result = 'win' THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN result = 'draw' THEN 1 ELSE 0 END) AS draws,
    SUM(CASE WHEN result = 'loss' THEN 1 ELSE 0 END) AS losses,
    AVG(CASE WHEN result = 'win' THEN 1 ELSE 0 END) AS win_rate,
    AVG(opponent_rating) AS avg_opponent_rating,
    MAX(end_at) AS last_played_at
FROM {{ ref('silver_games') }}
GROUP BY 1, 2, 3, 4
