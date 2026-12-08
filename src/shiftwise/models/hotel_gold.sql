-- Occupied rooms, in-house guests and room revenue per hotel per night, for stays that
-- happened (status Check-Out). The source has no room inventory, so capacity is estimated
-- as the busiest night observed in the window.
CREATE OR REPLACE TABLE gold_hotel_nightly AS
WITH nights AS (
    SELECT CAST(unnest(generate_series(
        getvariable('window_start'), getvariable('window_end'), INTERVAL 1 DAY
    )) AS DATE) AS night
),
stays AS (
    SELECT hotel, arrival_date, departure_date, guests, adr
    FROM silver_hotel_bookings
    WHERE status = 'Check-Out' AND nights > 0
)
SELECT
    h.hotel,
    n.night,
    count(s.hotel) AS rooms,
    coalesce(sum(s.guests), 0) AS guests,
    coalesce(sum(s.adr), 0) AS revenue
FROM nights n
CROSS JOIN (SELECT DISTINCT hotel FROM silver_hotel_bookings) h
LEFT JOIN stays s
    ON s.hotel = h.hotel AND n.night >= s.arrival_date AND n.night < s.departure_date
GROUP BY ALL;

CREATE OR REPLACE TABLE gold_hotel_capacity AS
SELECT hotel, max(rooms) AS est_rooms
FROM gold_hotel_nightly
GROUP BY hotel;
