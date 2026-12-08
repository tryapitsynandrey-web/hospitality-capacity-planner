-- One row per hotel booking with a real arrival date, stay length and guest count.
CREATE OR REPLACE TABLE silver_hotel_bookings AS
SELECT
    source_row AS booking_key,
    hotel,
    make_date(
        arrival_date_year,
        month(strptime(arrival_date_month, '%B')),
        arrival_date_day_of_month
    ) AS arrival_date,
    stays_in_weekend_nights + stays_in_week_nights AS nights,
    arrival_date + nights AS departure_date,
    is_canceled = 1 AS is_canceled,
    reservation_status AS status,
    lead_time,
    -- one booking in the source has a negative rate; it is treated as zero revenue
    greatest(adr, 0) AS adr,
    adults + coalesce(children, 0) + babies AS guests,
    market_segment,
    deposit_type,
    customer_type
FROM bronze_hotel_bookings;
