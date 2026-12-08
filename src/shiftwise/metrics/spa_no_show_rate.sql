-- kpi: Spa no-show rate
-- definition: Share of booked treatments where the guest did not turn up, per month.
-- numerator: Bookings with final status no_show (after late corrections).
-- denominator: Bookings that got a therapist and a start time (attended + no_show).
-- grain: month
-- source: synthetic (seeded spa layer)
SELECT
    date_trunc('month', date) AS month,
    sum(no_show) AS no_shows,
    sum(booked) AS booked_treatments,
    no_shows / nullif(booked_treatments, 0) AS no_show_rate
FROM gold_spa_hourly
GROUP BY ALL
ORDER BY month;
