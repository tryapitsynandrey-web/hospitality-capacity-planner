# 0003: Erlang C as a sensitivity tool, solved ahead of time

**Context.** The staffing question is how many therapists each hour needs for a service target. A full simulation per scenario would be slower and harder to explain; a forecast would claim more than the data supports.

**Decision.** Treat each weekday and opening hour as its own Erlang C queue, using average live requests and a handling time of mean treatment length plus a 10-minute room reset. Report therapist-hours, the share of guests starting within 30 minutes, hours meeting an 80% target and hours where offered load meets or exceeds cover. Solve every weekday, hour and team size from 1 to 8 in Python and store the grid, so the page only looks results up.

**Consequences.** Erlang C assumes nobody gives up, while the simulation turns a guest away after an hour; the two disagree, and the report shows both per weekday. An hour where offered load reaches the therapists on shift has no steady-state solution and counts as 0% in the weighted service level. Average wait is shown only where the queue is stable. It assumes Poisson arrivals and exponential treatment times. Treatments that span hours and therapist breaks are not modelled.
