-- kpi: Spa therapist utilisation
-- definition: Share of rostered therapist time spent in booked treatments, by weekday and opening hour.
-- numerator: Booked treatment minutes in the hour (attended and no-show; a no-show holds the slot).
-- denominator: Rostered therapist minutes in the hour.
-- grain: weekday (1 = Monday), hour
-- source: synthetic (seeded spa layer driven by the Resort's reconstructed nightly in-house guest count)
SELECT
    weekday,
    hour,
    sum(booked_min) AS booked_minutes,
    sum(rostered_min) AS rostered_minutes,
    booked_minutes / nullif(rostered_minutes, 0) AS utilisation
FROM gold_spa_hourly
GROUP BY ALL
ORDER BY weekday, hour;
