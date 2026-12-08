-- kpi: Revenue per available room (RevPAR, estimated)
-- definition: Room revenue per estimated available room-night, per hotel and month.
-- numerator: Room revenue (sum of nightly rates for nights stayed).
-- denominator: Estimated rooms x nights in the month inside the window.
-- grain: hotel, month
-- source: real (Hotel Booking Demand); capacity is an estimate, not inventory
SELECT
    n.hotel,
    date_trunc('month', n.night) AS month,
    sum(n.revenue) AS room_revenue,
    any_value(c.est_rooms) * count(*) AS capacity_nights,
    room_revenue / capacity_nights AS revpar
FROM gold_hotel_nightly n
JOIN gold_hotel_capacity c USING (hotel)
GROUP BY ALL
ORDER BY hotel, month;
