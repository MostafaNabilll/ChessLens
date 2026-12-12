-- Results by how the opponent was rated compared with the player at game time.
WITH bucketed AS (
    SELECT
        *,
        CASE
            WHEN rating_diff > 200 THEN 'much_lower'
            WHEN rating_diff > 50 THEN 'lower'
            WHEN rating_diff >= -50 THEN 'equal'
            WHEN rating_diff >= -200 THEN 'higher'
            ELSE 'much_higher'
        END AS rating_bucket
    FROM {{ ref('silver_games') }}
)

SELECT
    username,
    time_class,
    rating_bucket,
    COUNT(*) AS games_played,
    AVG(CASE WHEN result = 'win' THEN 1 ELSE 0 END) AS win_rate,
    AVG(CASE WHEN result = 'draw' THEN 1 ELSE 0 END) AS draw_rate,
    AVG(CASE WHEN result = 'loss' THEN 1 ELSE 0 END) AS loss_rate,
    AVG(opponent_rating) AS avg_opponent_rating,
    SUM(CASE WHEN result = 'win' AND rating_diff < 0 THEN 1 ELSE 0 END) AS wins_vs_higher_rated
FROM bucketed
GROUP BY 1, 2, 3
