-- For every game: how many losses in a row came right before it.
-- A streak only carries over if the previous game ended less than an hour earlier,
-- so a bad Monday doesn't make Friday's first game count as "tilted".
WITH ordered AS (
    SELECT
        username, game_id, end_at, time_class, result, result_type,
        player_rating, opponent_rating,
        CASE WHEN result = 'loss' THEN 1 ELSE 0 END AS is_loss,
        LAG(end_at) OVER (PARTITION BY username ORDER BY end_at) AS prev_end_at
    FROM {{ ref('silver_games') }}
),

grouped AS (
    SELECT
        *,
        -- A new streak group starts after any non-loss or any break of an hour or more
        SUM(CASE WHEN is_loss = 0 OR prev_end_at IS NULL OR end_at - prev_end_at >= INTERVAL 1 HOUR THEN 1 ELSE 0 END)
            OVER (PARTITION BY username ORDER BY end_at ROWS UNBOUNDED PRECEDING) AS streak_group
    FROM ordered
),

running AS (
    SELECT
        *,
        SUM(is_loss) OVER (
            PARTITION BY username, streak_group ORDER BY end_at ROWS UNBOUNDED PRECEDING
        ) AS losses_through_this_game
    FROM grouped
)

SELECT
    username,
    game_id,
    end_at,
    time_class,
    result,
    result_type,
    player_rating,
    opponent_rating,
    CASE
        WHEN prev_end_at IS NULL OR end_at - prev_end_at >= INTERVAL 1 HOUR THEN 0
        ELSE COALESCE(LAG(losses_through_this_game) OVER (PARTITION BY username ORDER BY end_at), 0)
    END AS consecutive_losses_before,
    consecutive_losses_before >= 3 AS is_tilted
FROM running
