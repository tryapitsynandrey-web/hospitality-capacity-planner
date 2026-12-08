# 0002: Estimate room capacity as the busiest night

**Context.** Occupancy and RevPAR need rooms available per night. Hotel Booking Demand has bookings only, not the hotels' room inventory, and the article does not state it.

**Decision.** Capacity for each hotel is the largest number of occupied rooms on any night in the window (`gold_hotel_capacity`): 187 for the resort and 226 for the city hotel.

**Consequences.** Occupancy is a peak-normalised proxy. If the hotel never filled, its real room count is larger than the estimate, so this occupancy reads higher than occupancy against true inventory, and it reaches 100% by construction on the peak night; periods within one hotel share a common denominator, but the figure does not compare with other hotels. RevPAR uses the same estimate. The report and the KPI dictionary state this wherever occupancy appears.
