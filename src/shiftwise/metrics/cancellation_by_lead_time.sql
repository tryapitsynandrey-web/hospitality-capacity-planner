-- kpi: Cancellation rate by booking lead time
-- definition: Share of bookings that were cancelled (including no-shows, as flagged in the source), by how far ahead they were made.
-- numerator: Bookings with is_canceled = 1.
-- denominator: All bookings arriving inside the window.
-- grain: hotel, lead-time band
-- source: real (Hotel Booking Demand)
SELECT
    hotel,
    CASE
        WHEN lead_time < 7 THEN '0-6 days'
        WHEN lead_time < 30 THEN '7-29 days'
        WHEN lead_time < 90 THEN '30-89 days'
        WHEN lead_time < 180 THEN '90-179 days'
        ELSE '180+ days'
    END AS lead_band,
    min(lead_time) AS band_start,
    count(*) AS bookings,
    count(*) FILTER (WHERE is_canceled) AS cancelled,
    cancelled / bookings AS cancellation_rate
FROM silver_hotel_bookings
WHERE arrival_date BETWEEN getvariable('window_start') AND getvariable('window_end')
GROUP BY ALL
ORDER BY hotel, band_start;
