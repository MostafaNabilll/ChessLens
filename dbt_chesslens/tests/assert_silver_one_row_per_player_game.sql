-- Each player should see each game once.
SELECT username, game_id, COUNT(*) AS copies
FROM {{ ref('silver_games') }}
GROUP BY 1, 2
HAVING COUNT(*) > 1
