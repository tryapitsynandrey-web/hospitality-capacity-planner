-- Latest version of each spa booking; exact re-exports collapse into one row.
CREATE OR REPLACE TABLE silver_spa_bookings AS
SELECT * EXCLUDE (_file, rn)
FROM (
    SELECT
        *,
        row_number() OVER (PARTITION BY booking_id ORDER BY updated_at DESC, _file DESC) AS rn
    FROM bronze_spa_bookings
)
WHERE rn = 1;

CREATE OR REPLACE TABLE silver_roster AS
SELECT DISTINCT date, therapist_id, shift_start, shift_end
FROM bronze_roster;
