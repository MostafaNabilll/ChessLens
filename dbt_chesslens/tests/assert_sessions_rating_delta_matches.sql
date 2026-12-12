-- rating_delta must equal rating_end minus rating_start.
SELECT *
FROM {{ ref('gold_sessions') }}
WHERE rating_delta != rating_end - rating_start
