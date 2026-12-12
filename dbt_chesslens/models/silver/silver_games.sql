{{
    config(
        materialized='incremental',
        unique_key=['username', 'game_id'],
        incremental_strategy='delete+insert',
        on_schema_change='append_new_columns'
    )
}}

WITH base AS (
    SELECT
        b.game_url,
        b.game_json,
        b.username,
        CASE
            WHEN LOWER(json_extract_string(b.game_json, '$.white.username')) = b.username THEN 'white'
            ELSE 'black'
        END AS player_color
    FROM {{ ref('bronze_raw_games') }} b
    -- Standard chess only: Chess960, bughouse and other variants have no comparable openings
    WHERE json_extract_string(b.game_json, '$.rules') = 'chess'
    {% if is_incremental() %}
        {% if var('username') %}
        AND b.username = '{{ var("username") | lower | replace("'", "") }}'
        {% endif %}
        AND NOT EXISTS (
            SELECT 1 FROM {{ this }} t
            WHERE t.username = b.username
              AND t.game_url = b.game_url
        )
    {% endif %}
),

sides AS (
    SELECT
        *,
        player_color AS me,
        CASE WHEN player_color = 'white' THEN 'black' ELSE 'white' END AS them
    FROM base
),

parsed AS (
    SELECT
        game_url,
        game_json,
        username,
        player_color,
        json_extract(game_json, '$.' || me || '.rating')::INT AS player_rating,
        json_extract(game_json, '$.' || them || '.rating')::INT AS opponent_rating,
        json_extract_string(game_json, '$.' || them || '.username') AS opponent_username,
        json_extract_string(game_json, '$.' || me || '.result') AS raw_result,
        json_extract_string(game_json, '$.' || them || '.result') AS opponent_result_type,
        REPLACE(
            REGEXP_EXTRACT(json_extract_string(game_json, '$.eco'), '/openings/(.*)', 1),
            '-', ' '
        ) AS opening_name
    FROM sides
)

SELECT
    json_extract_string(game_json, '$.uuid') AS game_id,
    game_url,
    username,
    to_timestamp(json_extract(game_json, '$.end_time')::BIGINT) AS end_at,
    json_extract_string(game_json, '$.time_control') AS time_control,
    json_extract_string(game_json, '$.time_class') AS time_class,
    player_color,
    player_rating,
    opponent_rating,
    opponent_username,
    player_rating - opponent_rating AS rating_diff,
    CASE
        WHEN raw_result = 'win' THEN 'win'
        WHEN raw_result IN ('repetition', 'stalemate', 'timevsinsufficient', 'insufficient', 'agreed', '50moves') THEN 'draw'
        ELSE 'loss'
    END AS result,
    raw_result AS result_type,
    opponent_result_type,
    NULLIF(opening_name, '') AS opening_name,
    NULLIF(REGEXP_REPLACE(opening_name, '\s+\d+\..*$', ''), '') AS opening_family,
    json_extract_string(game_json, '$.eco') AS opening_eco,
    json_extract_string(game_json, '$.pgn') AS pgn
FROM parsed
