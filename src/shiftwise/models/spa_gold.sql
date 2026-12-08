-- Spa demand, outcomes, booked minutes and rostered minutes per day and opening hour.
-- Demand is counted in the hour the guest asked for; minutes are split across the hours
-- a treatment or a shift actually covers. No-shows hold their slot, so they count as booked.
CREATE OR REPLACE TABLE gold_spa_hourly AS
WITH days AS (
    SELECT DISTINCT CAST(requested_start AS DATE) AS date FROM silver_spa_bookings
    UNION
    SELECT DISTINCT date FROM silver_roster
),
hours AS (
    SELECT d.date, h.hour, d.date + to_hours(h.hour) AS h0, d.date + to_hours(h.hour + 1) AS h1
    FROM days d, range(9, 21) h(hour)
),
req AS (
    SELECT
        CAST(requested_start AS DATE) AS date,
        hour(requested_start) AS hour,
        count(*) AS requests,
        count(*) FILTER (WHERE status = 'cancelled') AS cancelled,
        count(*) FILTER (WHERE status = 'turned_away') AS turned_away,
        count(*) FILTER (WHERE status IN ('attended', 'no_show')) AS booked,
        count(*) FILTER (WHERE status = 'attended') AS attended,
        count(*) FILTER (WHERE status = 'no_show') AS no_show,
        count(*) FILTER (
            WHERE status IN ('attended', 'no_show')
            AND date_diff('minute', requested_start, start) <= 30
        ) AS started_within_30,
        sum(price_cents) FILTER (WHERE status = 'attended') AS revenue_cents
    FROM silver_spa_bookings
    GROUP BY ALL
),
busy AS (
    SELECT
        h.date,
        h.hour,
        sum(date_diff(
            'minute', greatest(b.start, h.h0), least(b.start + to_minutes(b.duration_min), h.h1)
        )) AS booked_min
    FROM hours h
    JOIN silver_spa_bookings b
        ON b.start < h.h1 AND b.start + to_minutes(b.duration_min) > h.h0
    WHERE b.status IN ('attended', 'no_show')
    GROUP BY ALL
),
staff AS (
    SELECT
        h.date,
        h.hour,
        count(*) AS therapists,
        sum(date_diff('minute', greatest(r.shift_start, h.h0), least(r.shift_end, h.h1)))
            AS rostered_min
    FROM hours h
    JOIN silver_roster r ON r.shift_start < h.h1 AND r.shift_end > h.h0
    GROUP BY ALL
)
SELECT
    h.date,
    h.hour,
    isodow(h.date) AS weekday,
    coalesce(req.requests, 0) AS requests,
    coalesce(req.cancelled, 0) AS cancelled,
    coalesce(req.turned_away, 0) AS turned_away,
    coalesce(req.booked, 0) AS booked,
    coalesce(req.attended, 0) AS attended,
    coalesce(req.no_show, 0) AS no_show,
    coalesce(req.started_within_30, 0) AS started_within_30,
    coalesce(req.revenue_cents, 0) AS revenue_cents,
    coalesce(busy.booked_min, 0) AS booked_min,
    coalesce(staff.therapists, 0) AS therapists,
    coalesce(staff.rostered_min, 0) AS rostered_min
FROM hours h
LEFT JOIN req USING (date, hour)
LEFT JOIN busy USING (date, hour)
LEFT JOIN staff USING (date, hour);
