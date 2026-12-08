-- kpi: Occupancy (estimated)
-- definition: Share of estimated room capacity that was occupied, per hotel and month.
-- numerator: Occupied room-nights (stays with status Check-Out).
-- denominator: Estimated rooms (busiest night in the window) x nights in the month inside the window.
-- grain: hotel, month
-- source: real (Hotel Booking Demand); capacity is an estimate, not inventory
SELECT
    n.hotel,
    date_trunc('month', n.night) AS month,
    sum(n.rooms) AS room_nights,
    any_value(c.est_rooms) * count(*) AS capacity_nights,
    room_nights / capacity_nights AS occupancy
FROM gold_hotel_nightly n
JOIN gold_hotel_capacity c USING (hotel)
GROUP BY ALL
ORDER BY hotel, month;
