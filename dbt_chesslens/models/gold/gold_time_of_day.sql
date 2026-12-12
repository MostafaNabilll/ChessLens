-- One row per game with the fields needed for a day/hour breakdown.
-- Bucketing happens in the dashboard, in the visitor's own time zone.
SELECT
    username,
    game_id,
    end_at,
    time_class,
    result,
    rating_diff
FROM {{ ref('silver_games') }}
