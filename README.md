# U.S. Transit Ridership Recovery, 2019–2025

**In 2025, heavy rail at four major U.S. transit agencies recorded 82.2% of its 2019 boardings despite operating 114.2% of its 2019 service hours. Bus boardings were closer to baseline at 91.6%, with hours nearly unchanged (99.9%).**

![Two time series panels comparing annual boardings and service hours for heavy rail and bus, indexed to 2019](artifacts/recovery.svg)

## What the numbers show

| Directly operated mode | 2019 boardings | 2025 boardings | 2025 boardings / 2019 | 2025 hours / 2019 | Boardings per hour, 2019 → 2025 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Heavy rail | 3.340B | 2.746B | 82.2% | 114.2% | 115.7 → 83.3 |
| Bus | 1.151B | 1.054B | 91.6% | 99.9% | 47.2 → 43.3 |

- **The gap between modes wasn't just New York.** Excluding MTA New York City Transit, heavy rail reached **70.0%** of its 2019 boardings; bus reached **87.7%**. New York made up **408.8 million** of the four agencies' **593.5 million** heavy-rail boarding shortfall against 2019. It also had the largest starting ridership by far.
- **Every rail system operated more hours and recorded fewer boardings.** Chicago's heavy rail had the largest gap between its two indexes: **63.3%** of 2019 boardings with **118.4%** of 2019 hours. Boston bus was different: boardings and hours both fell to around **84%** of baseline, while boardings per hour were roughly unchanged.
- **Service and usage moved in opposite directions for rail.** Across the four agencies, the change in heavy-rail hours accounted for **+414.8 million** boardings in the arithmetic decomposition, offset by **−1,008.3 million** from lower boardings per hour. These terms reconcile to the **−593.5 million** observed difference; neither term is a causal estimate.

**Planning use:** If deciding where to investigate rail utilization, start with Chicago's route, daypart, and service-frequency data. The agency-wide ratio points to a question; it doesn't say which service to cut or where to add capacity. Use the same comparison for bus within each network rather than ranking absolute bus versus rail productivity.

## Data and method

The study uses FTA's Complete Monthly Ridership dataset, which can include adjustments and estimates; it is not a reconstruction of the unadjusted agency submissions.[6] We analyze four agencies with both directly operated (`DO`) motor bus (`MB`) and heavy rail (`HR`): Massachusetts Bay Transportation Authority (`10003`), MTA New York City Transit (`20008`), Washington Metropolitan Area Transit Authority (`30030`), and Chicago Transit Authority (`50066`).[6] Other MTA reporting entities, other modes, and purchased service are outside scope. This is a purposive matched cohort, not a U.S. national estimate.

Boardings are **unlinked passenger trips** (`UPT`): a rider is counted each time they board, so transfers can count more than once. Service is measured with FTA's **vehicle revenue hours** (`VRH`).[3] Hours measure reported service, not seats, routes, occupancy, or reliability. Changes in schedules, network mix, and reporting can affect the comparison and are not separately identified here.

1. Require exactly 672 unique monthly records (4 agencies × 2 modes × 84 months), valid source flags, integer boardings, and positive integer hours. No missing month is filled with zero. SQLite sums to 56 agency–mode–year rows.
2. Within each mode, pool by summing boardings and hours separately. Compute boardings per hour as **sum(boardings) ÷ sum(hours)**, not a mean of agency rates. Index each mode and metric to its own 2019 total; repeat on the fixed three-agency cohort without NYCT.
3. For each agency and mode, write boardings as `hours × boardings per hour`. The symmetric bridge assigns `change in hours × mean endpoint rate` to hours and `change in rate × mean endpoint hours` to the rate. Python verifies the sum against the exact boarding change before rounding the published CSV. Summing within-mode effects describes this cohort; it does not estimate the impact of adding service.

## Reproduce

Python 3.11+ and its built-in SQLite support; no packages or API keys required. Run from the repository root:

```sh
python -m unittest discover -s tests -v
python rebuild.py --check
```

`--check` compares the generated outputs with the committed artifacts without changing them. Run `python rebuild.py` to regenerate them. The offline build uses the committed [annual snapshot](data/annual_snapshot.csv); it re-estimates the analysis but does not re-validate the provider's monthly rows.

For an end-to-end monthly replay (network on first run; cache on a local filesystem supporting hard links, such as NTFS):

```sh
python rebuild.py --from-source --check
```

The [source lock](data/source_lock.json) records the exact bounded API query, retrieval time, scoped digest and original response digest. The project hashes canonical sorted JSON rows with agency, mode, calendar month, both integer metrics, service type and source statuses. Each response must reproduce the locked scope; the rebuild refuses revised inputs instead of silently changing results. After a revision by FTA, use the original verified cache or reproduce the report offline. The publisher labels the underlying data Public Domain U.S. Government.[6]

| File | What to look at |
| --- | --- |
| [`artifacts/recovery.csv`](artifacts/recovery.csv) | Seven years of mode totals, rates and baseline indexes, with and without NYCT |
| [`artifacts/agency_change.csv`](artifacts/agency_change.csv) | 2019–2025 boarding gaps, endpoint ratios, and the two-component change for each agency and mode |
| [`sql/annual.sql`](sql/annual.sql) | Monthly-to-annual aggregation with explicit analytical grain |
| [`artifacts/recovery.svg`](artifacts/recovery.svg) | Side-by-side recovery trends on the same scale |

## Sources

[3] https://www.transit.dot.gov/ntd/national-transit-database-ntd-glossary — Federal Transit Administration — National Transit Database Glossary
[6] https://data.transportation.gov/api/views/8bui-9xvu — U.S. DOT Open Data — FTA Complete Monthly Ridership dataset metadata
