-- kpi: Average daily rate (ADR)
-- definition: Room revenue per occupied room-night, per hotel and month.
-- numerator: Sum of the booking's average daily rate over every night stayed.
-- denominator: Occupied room-nights.
-- grain: hotel, month
-- source: real (Hotel Booking Demand); currency as in the source (EUR)
SELECT
    hotel,
    date_trunc('month', night) AS month,
    sum(revenue) AS room_revenue,
    sum(rooms) AS room_nights,
    room_revenue / nullif(room_nights, 0) AS adr
FROM gold_hotel_nightly
GROUP BY ALL
ORDER BY hotel, month;
