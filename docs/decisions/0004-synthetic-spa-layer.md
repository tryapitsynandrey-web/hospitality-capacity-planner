# 0004: A seeded synthetic spa on top of real hotel guests

**Context.** Staffing analysis needs demand by hour and a rota. The hotel data has daily arrivals only, and no public dataset pairs hotel stays with spa bookings and therapist shifts.

**Decision.** Generate the spa: requests per hour scale with the Resort's reconstructed in-house guest count that night, shaped by fixed weekday and hour profiles; bookings follow first-come assignment to the earliest free therapist on shift, with a one-hour limit on waiting and no start that would run past closing time. The generator writes weekly CSV exports and plants duplicate rows, late corrections and missing roster shifts, recording each one in a manifest.

**Consequences.** Every spa number is labelled synthetic. Findings describe this model's mechanics, not a real spa. The manifest makes data-quality checks measurable (recall against known answers), which real data cannot offer. One seed (7) is published; tests check behaviour, not its exact values.
