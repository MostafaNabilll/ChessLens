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
        END AS rating_bucket,
        1.0 / (1 + POWER(10, -rating_diff / 400.0)) AS expected_score
    FROM {{ ref('silver_games') }}
)

SELECT
    username,
    time_class,
    rating_bucket,
    COUNT(*) AS games_played,
    AVG(CASE WHEN result = 'win' THEN 1 ELSE 0 END) AS win_rate,
    AVG(CASE WHEN result = 'draw' THEN 1 ELSE 0 END) AS draw_rate,
    AVG(CASE WHEN result = 'win' THEN 1 WHEN result = 'draw' THEN 0.5 ELSE 0 END) AS score,
    AVG(expected_score) AS expected_score,
    AVG(opponent_rating) AS avg_opponent_rating,
    SUM(CASE WHEN result = 'win' AND expected_score < 0.5 THEN 1 ELSE 0 END) AS upset_wins
FROM bucketed
GROUP BY 1, 2, 3
