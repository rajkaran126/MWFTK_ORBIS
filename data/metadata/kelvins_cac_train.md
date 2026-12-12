# Dataset provenance — ESA Kelvins Collision Avoidance Challenge (training set)

| Field | Value |
|---|---|
| Source page | https://kelvins.esa.int/collision-avoidance-challenge/data/ |
| File | `train_data.zip` → `train_data.csv` (stored in `data/raw/kelvins/`, git-ignored) |
| Download date | 2026-12-10 |
| Archive size | 87,718,091 bytes |
| Archive SHA-256 | `68362fe5629cc80f17291f2d73f733bf4e922675e37b91a8ee79afadb46f3edc` |
| CSV size | 233,600,296 bytes |
| Publisher | ESA Advanced Concepts Team (Kelvins), competition Oct–Dec 2019 |
| Licence | Not stated on the data or rules pages; site is "Copyright © European Space Agency". Publicly hosted for the challenge. Used here for research/education; **not redistributed** (not committed to git). |
| Cite | Uriot et al., "Spacecraft collision avoidance challenge: design and results of a machine learning competition", *Astrodynamics* (2022). |

## Measured characteristics (2026-12-10, pandas 3.1.2)

* 162,634 rows (CDMs), 103 columns, 13,154 unique `event_id`s — matches ESA's description.
* CDMs per event: median 13, max 23.
* `risk` is **log10 of collision probability** (ESA's own risk computation), range −30.0 … −1.443; median −17.871.
  **−30 is a floor value**: 8,349 of 13,154 events have a final risk of −30.
* `time_to_tca` in days, range −0.15 … 6.994 (a few CDMs carry slightly negative values).
* High-risk events (final-CDM risk ≥ −6): **365 of 13,154 (2.8 %)** — strong class imbalance.
* Events with at least one CDM available ≥ 2 days before TCA (48 h information gate): 11,942.
* Final CDM within 1 day of TCA: 9,463 events. In the other 3,691 events the last available "final" risk was
  issued more than a day before TCA, so the supervised target is less reliable for them (ESA filtered such
  events out of its test set).
* 50 columns contain missing values (most: `c_rcs_estimate` 32.5 %; chaser covariance terms ~5.7 %).
* `c_object_type`: DEBRIS 94,470 · UNKNOWN 50,542 · PAYLOAD 15,498 · ROCKET BODY 1,947 · TBA 177. 19 `mission_id`s.
* No absolute timestamps: events are anonymised, so a genuine chronological cross-event split is impossible;
  Phase 05 must use a grouped (event-level) split and document this limitation.
