# Recovering approximate dates for Kelvins events (space-weather matching)

SW-5 asks for a **time-respecting split**. The ESA Kelvins Collision Avoidance Challenge data is anonymised: each CDM
has `time_to_tca` (days before closest approach) but no calendar date, and `event_id` is shuffled. This document
describes how VYOMA recovers an **approximate** closest-approach (TCA) date for each event, how reliable it is, and how
the date is used. Code: `intelligence/preprocessing/dating.py`; tests: `tests/intelligence/test_leakage.py`.

## 1. Idea

Every CDM also records that day's space-weather indices: `F10` (10.7 cm solar radio flux), `F3M` (its 81-day mean
according to the dataset description), `SSN` (sunspot number) and `AP` (daily geomagnetic index). These values change
from day to day and follow the 2015–2019 decline of solar cycle 24, so a sequence of them is close to a fingerprint of
the calendar dates on which the CDMs were created.

Reference record: CelesTrak `SW-All.csv` (public, daily since 1957), downloaded by
`python scripts/fetch-space-weather.py` into `data/raw/space_weather/SW-All.csv`.

## 2. How the columns relate (calibrated on this data)

| Kelvins column | CelesTrak equivalent | Evidence |
|---|---|---|
| F10 | floor(`F10.7_OBS`) of the CDM's creation day | per-field match 100 % |
| SSN | `ISN` of the creation day | 99.7 % |
| AP | `AP_AVG` of the creation day | 100 % |
| F3M | floor(trailing **90-day** mean of `F10.7_OBS`, ending the previous day) | exact 80.9 %, mean abs. difference 0.38 (on 1,493 unambiguously dated events) |

F3M is **not** CelesTrak's 81-day centred or trailing mean (exact match only 11–39 %); a 90-day trailing window fitted
best among 27–129-day windows and offsets −10 to +10 days. Because it is exact only ~81 % of the time, it is used as
a soft tie-breaker, not an exact key.

## 3. Dating an event

For every candidate TCA day *D* from 2015-01-01 to 2020-01-10, each CDM is compared with the record of its creation day
*D − floor(time_to_tca)*:

    score(D) = (exact matches of F10, SSN and AP, as a fraction over the event's CDMs)
               − 0.1 × mean |F3M − reference 90-day mean|

The event gets the best-scoring day (`tca_date`), the earliest and latest days scoring within 0.02 of it
(`tca_earliest`, `tca_latest`: the plausible range) and the **margin** over the best day more than 3 days away.
Results are cached in `data/processed/event_dates.csv`.

## 4. How reliable it is

* **Split-half check** (events with ≥ 4 CDMs; each event's CDMs split into two halves, dated independently):

| Margin | Share of events | Halves agree within 1 day | within 7 days |
|---|---|---|---|
| > 0.05 | 46 % | 93.6 % | 96.3 % |
| > 0.10 | 29 % | 98.0 % | 99.4 % |
| > 0.20 | 8 % | 98.2 % | 100 % |

* **Coverage over time:** confidently dated events cover 2015 to mid-2018 well. During the deep solar minimum
  (late 2018–2019) many days are indistinguishable (F10 ≈ 70, SSN = 0, low AP), so those dates are least certain.
* **No independent ground truth:** `event_id` does not follow time (Spearman ≈ 0.00 against recovered dates), so it
  cannot be used as a check. The method is our own; we found no published precedent.
* **Not dated:** 307 of the 9,463 events with a reliable target carry no space-weather values; they are left out.

## 5. How the dates are used

* **Chronological split** (`split_events(ev, dates)`): the earliest 70 % of dated events train, the next 15 %
  validate, the latest 15 % test.

| Partition | Events | Dangerous | Recovered TCA dates | Margin > 0.05 |
|---|---|---|---|---|
| Train | 6,409 | 72 | 2015-01-03 → 2018-06-24 | 94 % |
| Validation | 1,374 | 12 | 2018-06-24 → 2018-11-17 | 75 % |
| Test | 1,373 | 16 | 2018-11-17 → 2020-01-04 | 61 % |

  6.2 % of events have a plausible range that crosses a partition boundary, so a small amount of order error remains.
* **Early stopping** uses the latest ~1/7 (by date) of each training window, extended back until it holds at least two
  dangerous events.
* **Model selection** uses forward-chaining cross-validation over train + validation: the events are cut into 4
  date-ordered blocks; fold *k* trains on blocks before *k* and is scored on block *k* (3 folds). Out-of-fold
  predictions are pooled: alarm model = highest PR-AUC, risk-value model = lowest MAE. The test set is never used.

## 6. Limitations

* The dates are estimates; the split is "time-respecting" only as far as these estimates are right.
* The test period (late 2018–2019) is the hardest to date and has few dangerous events (11–16 per horizon), so test
  metrics remain uncertain.
* Space weather is also a model input (F10, AP); dating uses it only to order events, never as a target.
