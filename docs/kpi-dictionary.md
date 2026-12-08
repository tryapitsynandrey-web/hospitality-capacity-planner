# KPI dictionary

Generated from the headers of `src/shiftwise/metrics/*.sql` by `shiftwise dictionary`. Do not edit by hand; CI fails if this file is out of date.

## Average daily rate (ADR)

Room revenue per occupied room-night, per hotel and month.

- **Numerator:** Sum of the booking's average daily rate over every night stayed.
- **Denominator:** Occupied room-nights.
- **Grain:** hotel, month
- **Source:** real (Hotel Booking Demand); currency as in the source (EUR)
- **SQL:** [`metrics/adr.sql`](../src/shiftwise/metrics/adr.sql)

## Cancellation rate by booking lead time

Share of bookings that were cancelled (including no-shows, as flagged in the source), by how far ahead they were made.

- **Numerator:** Bookings with is_canceled = 1.
- **Denominator:** All bookings arriving inside the window.
- **Grain:** hotel, lead-time band
- **Source:** real (Hotel Booking Demand)
- **SQL:** [`metrics/cancellation_by_lead_time.sql`](../src/shiftwise/metrics/cancellation_by_lead_time.sql)

## Hotel no-show rate

Share of non-cancelled bookings where the guest did not arrive, per hotel and month of arrival.

- **Numerator:** Bookings with status No-Show.
- **Denominator:** Bookings with status Check-Out or No-Show.
- **Grain:** hotel, month
- **Source:** real (Hotel Booking Demand)
- **SQL:** [`metrics/hotel_no_show_rate.sql`](../src/shiftwise/metrics/hotel_no_show_rate.sql)

## Occupancy (estimated)

Share of estimated room capacity that was occupied, per hotel and month.

- **Numerator:** Occupied room-nights (stays with status Check-Out).
- **Denominator:** Estimated rooms (busiest night in the window) x nights in the month inside the window.
- **Grain:** hotel, month
- **Source:** real (Hotel Booking Demand); capacity is an estimate, not inventory
- **SQL:** [`metrics/occupancy.sql`](../src/shiftwise/metrics/occupancy.sql)

## Revenue per available room (RevPAR, estimated)

Room revenue per estimated available room-night, per hotel and month.

- **Numerator:** Room revenue (sum of nightly rates for nights stayed).
- **Denominator:** Estimated rooms x nights in the month inside the window.
- **Grain:** hotel, month
- **Source:** real (Hotel Booking Demand); capacity is an estimate, not inventory
- **SQL:** [`metrics/revpar.sql`](../src/shiftwise/metrics/revpar.sql)

## Spa no-show rate

Share of booked treatments where the guest did not turn up, per month.

- **Numerator:** Bookings with final status no_show (after late corrections).
- **Denominator:** Bookings that got a therapist and a start time (attended + no_show).
- **Grain:** month
- **Source:** synthetic (seeded spa layer)
- **SQL:** [`metrics/spa_no_show_rate.sql`](../src/shiftwise/metrics/spa_no_show_rate.sql)

## Spa turn-away rate

Share of live treatment requests with no start within 60 minutes that also finishes before closing, by weekday and requested hour.

- **Numerator:** Requests with status turned_away.
- **Denominator:** Requests that were not cancelled by the guest.
- **Grain:** weekday (1 = Monday), hour
- **Source:** synthetic (seeded spa layer driven by the Resort's reconstructed nightly in-house guest count)
- **SQL:** [`metrics/spa_turn_away_rate.sql`](../src/shiftwise/metrics/spa_turn_away_rate.sql)

## Spa therapist utilisation

Share of rostered therapist time spent in booked treatments, by weekday and opening hour.

- **Numerator:** Booked treatment minutes in the hour (attended and no-show; a no-show holds the slot).
- **Denominator:** Rostered therapist minutes in the hour.
- **Grain:** weekday (1 = Monday), hour
- **Source:** synthetic (seeded spa layer driven by the Resort's reconstructed nightly in-house guest count)
- **SQL:** [`metrics/spa_utilisation.sql`](../src/shiftwise/metrics/spa_utilisation.sql)

## Staff-to-demand ratio

Rostered therapist hours per 10 live treatment requests, by weekday.

- **Numerator:** Rostered therapist minutes / 60.
- **Denominator:** Requests not cancelled by the guest, divided by 10.
- **Grain:** weekday (1 = Monday)
- **Source:** synthetic (seeded spa layer)
- **SQL:** [`metrics/staff_to_demand.sql`](../src/shiftwise/metrics/staff_to_demand.sql)
