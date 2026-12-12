-- Raw chess.com JSON, one row per game per player, untouched.
SELECT
    game_url,
    game_json,
    username,
    ingested_at
FROM {{ source('raw', 'raw_games') }}
