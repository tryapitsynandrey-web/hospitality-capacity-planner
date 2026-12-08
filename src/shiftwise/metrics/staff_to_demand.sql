-- kpi: Staff-to-demand ratio
-- definition: Rostered therapist hours per 10 live treatment requests, by weekday.
-- numerator: Rostered therapist minutes / 60.
-- denominator: Requests not cancelled by the guest, divided by 10.
-- grain: weekday (1 = Monday)
-- source: synthetic (seeded spa layer)
SELECT
    weekday,
    sum(rostered_min) / 60.0 AS rostered_hours,
    sum(requests - cancelled) AS live_requests,
    rostered_hours / nullif(live_requests / 10.0, 0) AS hours_per_10_requests
FROM gold_spa_hourly
GROUP BY ALL
ORDER BY weekday;
