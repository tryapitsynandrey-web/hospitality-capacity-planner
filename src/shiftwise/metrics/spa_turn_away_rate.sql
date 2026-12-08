-- kpi: Spa turn-away rate
-- definition: Share of live treatment requests with no start within 60 minutes that also finishes before closing, by weekday and requested hour.
-- numerator: Requests with status turned_away.
-- denominator: Requests that were not cancelled by the guest.
-- grain: weekday (1 = Monday), hour
-- source: synthetic (seeded spa layer driven by the Resort's reconstructed nightly in-house guest count)
SELECT
    weekday,
    hour,
    sum(requests - cancelled) AS live_requests,
    sum(turned_away) AS turned_away_requests,
    turned_away_requests / nullif(live_requests, 0) AS turn_away_rate
FROM gold_spa_hourly
GROUP BY ALL
ORDER BY weekday, hour;
