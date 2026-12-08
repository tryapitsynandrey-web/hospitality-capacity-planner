-- kpi: Hotel no-show rate
-- definition: Share of non-cancelled bookings where the guest did not arrive, per hotel and month of arrival.
-- numerator: Bookings with status No-Show.
-- denominator: Bookings with status Check-Out or No-Show.
-- grain: hotel, month
-- source: real (Hotel Booking Demand)
SELECT
    hotel,
    date_trunc('month', arrival_date) AS month,
    count(*) FILTER (WHERE status = 'No-Show') AS no_shows,
    count(*) FILTER (WHERE status IN ('Check-Out', 'No-Show')) AS expected_arrivals,
    no_shows / nullif(expected_arrivals, 0) AS no_show_rate
FROM silver_hotel_bookings
WHERE arrival_date BETWEEN getvariable('window_start') AND getvariable('window_end')
GROUP BY ALL
ORDER BY hotel, month;
