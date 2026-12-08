# Hotel and spa capacity planner: occupancy, cancellations and staffing scenarios in SQL

[![CI](https://github.com/tryapitsynandrey-web/hospitality-capacity-planner/actions/workflows/ci.yml/badge.svg)](https://github.com/tryapitsynandrey-web/hospitality-capacity-planner/actions/workflows/ci.yml)

**ShiftWise** answers a duty manager's question with data: is the spa staffed for the hours guests actually want? It takes raw exports, reconciles them into a DuckDB warehouse, defines every KPI in its own SQL file, tests staffing changes with Erlang C, and writes a weekly brief with three recommendations.

Hotel figures come from **119,390 real bookings** at two Portuguese hotels (Hotel Booking Demand, Antonio et al., 2019). The spa is **synthetic and seeded**: 16,720 treatment requests whose nightly volume scales with the Resort's reconstructed in-house guest count, booked against a therapist rota, exported in weekly files with known data problems planted in them.

**Live:** [capacity report](https://tryapitsynandrey-web.github.io/hospitality-capacity-planner/) · [weekly brief](https://tryapitsynandrey-web.github.io/hospitality-capacity-planner/brief.html)

![Report: KPI row with week-on-week change and the monthly occupancy chart](docs/img/report.png)

![Staffing explorer: precomputed Erlang C service level by weekday, hour and team size](docs/img/staffing.png)

## Results

<!-- results:start -->
**Weekly brief**, Resort Hotel and spa, week of 21 Aug 2017 (hotel figures real, spa synthetic):

| Measure | This week | Week before | Change |
|---|---|---|---|
| Resort occupancy (est.) | 97.3% | 97.6% | -0.2 pts |
| ADR | €202 | €198 | +2% |
| RevPAR (est.) | €196 | €193 | +2% |
| Cancellation rate (arrivals that week) | 36.2% | 41.2% | -5.0 pts |
| Spa requests (excl. cancelled) | 207 | 192 | +8% |
| Spa turn-away rate | 19.3% | 26.0% | -6.7 pts |
| Therapist utilisation | 59.5% | 52.9% | +6.6 pts |
| Spa no-show rate | 2.4% | 6.3% | -3.9 pts |
| Spa revenue | €12,790 | €11,295 | +13% |

**Staffing scenarios** (Erlang C per weekday and hour, target 80% of guests starting within 30 minutes):

| Scenario | Therapist-hours | Started within 30 min | Hours meeting target | Overloaded hours |
|---|---|---|---|---|
| Baseline | 256 | 58% | 41 / 84 | 10 |
| +1 therapist on Saturday | 264 | 61% | 41 / 84 | 8 |
| Shift the weekday peak later | 256 | 60% | 45 / 84 | 21 |
| Later weekday peak + Saturday cover | 264 | 63% | 45 / 84 | 19 |
| Staff every hour to target | 295 | 90% | 84 / 84 | 0 |
| Demand 20% lower | 256 | 72% | 47 / 84 | 4 |

Baseline worst hour: Fri 11:00. Planted data problems caught: duplicate export rows 74/74, late corrections 120/120, treatments outside the roster 12/12. A rerun over the same 224 export files loaded 0 and left the tables unchanged.

Generated from `artefacts/summary.json` (seed 7, 119,390 hotel bookings, 16,720 spa requests).
<!-- results:end -->

## What the numbers support

**The rota's main problem is a time-of-day mismatch, not only its size.** Across the two years, therapists are booked for 43% of their rostered time, yet 14% of guests who still wanted a treatment were turned away (2,155 of 15,411). The two happen at different hours: 09:00, and 13:00 and 14:00 when both shifts overlap, sit under 35% utilisation, while late afternoons and weekend evenings turn the most guests away.

**One worked decision: add a late shift on Saturday, do not move shifts wholesale.** On average demand the current rota starts 58% of guests within 30 minutes and is overloaded (offered load, arrivals times average handling time, at least the therapists on shift) in 10 of the 84 weekly opening hours. One extra Saturday late shift, 8 therapist-hours a week, lifts that to 61% and cuts overloaded hours to 8. It is a small step: 41 of 84 hours still meet the target, and Fri 11:00 stays the worst hour. Moving one early shift to a late shift on weekdays looks better on the headline: 45 hours meet the target instead of 41. But it leaves 21 hours overloaded instead of 10, because the mornings lose their cover. Meeting the target in every hour would take 295 therapist-hours a week instead of 256, staffed hour by hour, which no shift pattern here achieves.

**Erlang C and the simulation disagree, and the report shows both.** The simulated spa turns a guest away after an hour, which drains its queue; Erlang C assumes everyone waits and scores overloaded hours as 0% by convention. Per weekday, the simulation starts 67–75% of live requests within 30 minutes, and Erlang C on the same rota gives 53–63%, lower on all seven days in this run. The scenarios are sensitivity analysis on staffing, not a forecast of service.

**Long lead times cancel most.** At the Resort Hotel, 6% of bookings made less than a week ahead were cancelled, against 42% of those made 180 days or more ahead (City Hotel: 12% to 64%). The brief turns that into a deposit or reconfirmation trial for the riskiest band, run on a random half of its bookings against the other half in the same weeks, tracking conversion and no-shows as well as cancellations. It is labelled a hypothesis: the data shows who cancels, not why.

## How it works

```mermaid
flowchart LR
    A[Hotel Booking Demand CSV<br/>pinned URL + sha256] --> B[bronze_hotel_bookings]
    B --> C[silver / gold hotel<br/>nightly rooms, guests, revenue]
    C --> D[Synthetic spa generator<br/>seeded, planted DQ issues + manifest]
    D --> E[Weekly CSV exports]
    E -->|load ledger: once per file| F[bronze spa + roster]
    F --> G[silver: latest version<br/>gold: spa by day and hour]
    G --> H[metrics/*.sql KPIs]
    G --> I[Reconciliation<br/>scored against the manifest]
    G --> J[Erlang C scenarios<br/>+ precomputed grid]
    H & I & J --> K[artefacts/summary.json]
    K --> L[Static site + weekly brief<br/>GitHub Pages]
    K --> M[README results]
```

- **Ingest** ([`data.py`](src/shiftwise/data.py)): the CSV is fetched from a pinned commit of the TidyTuesday mirror and checked against its sha256; a mismatch stops the run. It is read with an explicit 32-column schema. The raw file is never committed.
- **Warehouse** ([`etl.py`](src/shiftwise/etl.py), [`models/`](src/shiftwise/models/)): bronze, silver and gold tables in DuckDB. Weekly spa exports are appended through a load ledger keyed by file name and sha256. A rerun skips files it has seen; a file that comes back with different content raises an error instead of being merged silently. Silver keeps the latest version of each booking, so late corrections win.
- **Spa generator** ([`synth/spa.py`](src/shiftwise/synth/spa.py)): requests per hour follow the Resort's reconstructed nightly in-house guest count and a weekday and hour profile. Each request is booked with the earliest free therapist on shift, or turned away if the wait would exceed an hour. It plants duplicate rows, late corrections and missing roster shifts, and writes down exactly which ones in `manifest.json`.
- **Reconciliation** ([`reconcile.py`](src/shiftwise/reconcile.py)): SQL checks find the planted problems and are scored against the manifest. Checks on the real hotel data report counts only, because there is no answer key.
- **KPIs** ([`metrics/`](src/shiftwise/metrics/)): one SQL file per KPI with a header giving its definition, numerator, denominator, grain and source. [`docs/kpi-dictionary.md`](docs/kpi-dictionary.md) is generated from those headers, and CI fails if it is out of date. The KPIs have known-answer tests on a warehouse small enough to check by hand.
- **Staffing** ([`planning/`](src/shiftwise/planning/)): Erlang C per weekday and hour, checked against a published worked example. Six named scenarios report therapist-hours against service; a grid of every weekday, hour and team size from 1 to 8 is solved in Python and stored, so the page's explorer only looks results up.
- **Brief and site** ([`brief.py`](src/shiftwise/brief.py), [`report/`](src/shiftwise/report/)): the brief compares the last full week with the one before and picks recommendations by fixed rules. The site is plain HTML with inline SVG, rendered by Jinja from `artefacts/summary.json` only; GitHub Pages renders the committed artefact and never reruns the pipeline.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12–3.14. The first run downloads the 17 MB bookings file.

```bash
uv sync
uv run shiftwise demo      # fetch + run + report; open site/index.html
```

Step by step:

```bash
uv run shiftwise fetch     # download and verify the CSV into data/cache/
uv run shiftwise run       # warehouse, spa exports, checks, KPIs, scenarios -> artefacts/summary.json
uv run shiftwise report    # site/index.html and site/brief.html from the summary
uv run shiftwise readme    # refresh the results block above
```

Checks:

```bash
make lint        # ruff, pyright (strict), KPI dictionary is current
make test        # unit tests on small fixtures, no download needed
make test-data   # full run on the real file (after `shiftwise fetch`)
```

## Limitations

- The spa, its therapists, prices and data problems are synthetic. Its demand follows real hotel guest counts, but the weekday and hour shapes and the treatment mix are assumptions set in the generator, so the staffing findings describe this model, not a real spa.
- The source has no room inventory. Capacity is each hotel's busiest night in the window, a peak-normalised proxy: occupancy near 100% means "as full as it ever got", and it likely reads higher than occupancy against the real room count. Room revenue is reconstructed from each booking's ADR. Arrivals start on 1 July 2015, so the analysis starts on 15 July; that reduces, but cannot remove, the gap from earlier arrivals still in house. July 2015 is a half month.
- 12 of 3,560 roster shifts are missing on purpose (a planted data problem, 0.3% of rostered minutes). Utilisation divides by rostered minutes, so it reads slightly high.
- Erlang C treats each hour as a steady queue with one skill and no abandonment, and ignores treatments that span two hours and therapist breaks.
- Only one pipeline run is published. Its numbers depend on the generator seed (7); the tests check behaviour, not these exact values.

## Data and licence

Hotel Booking Demand: Nuno Antonio, Ana de Almeida and Luis Nunes, "Hotel booking demand datasets", *Data in Brief* 22 (2019) 41–49, [doi:10.1016/j.dib.2018.11.126](https://doi.org/10.1016/j.dib.2018.11.126); the article is CC BY 4.0. The file is read from the [TidyTuesday 2020-02-11 mirror](https://github.com/rfordatascience/tidytuesday/tree/master/data/2020/2020-02-11); that repository declares CC0. Neither notice is a licence for this CSV specifically, so this repository publishes only aggregates and does not redistribute the file. The code here is MIT. Only aggregates are published here; see the [data card](docs/data-cards/hotel-booking-demand.md).

Code: MIT, see [LICENSE](LICENSE).
