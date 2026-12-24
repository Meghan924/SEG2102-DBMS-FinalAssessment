# Quasi-identifiers and analysis queries

Member C. This file fixes two things before any privacy method is built:

1. Which columns count as quasi-identifiers (QIs).
2. The fixed set of analysis queries that every approach must answer, and how their error is measured.

All numbers below come from `notebooks/02_uniqueness_check.ipynb`, run on the cleaned data
(one encounter per patient, Male and Female only: 71,515 patients). Result files are in `results/uniqueness_*.csv`
and `results/charts/uniqueness_*.png`.

## 1. Uniqueness check

### Method

For a set of columns, patients with the same values in all of them form one equivalence class.
A patient alone in their class (size 1) is unique: an attacker who knows those columns can pick them out.
We measured the share of patients who are unique, in a class smaller than 5, and in a class smaller than 10.

### Adding QIs one at a time (full cleaned set)

| QIs known to the attacker | Classes | Unique (%) | Class < 5 (%) | Class < 10 (%) |
|---|---:|---:|---:|---:|
| age | 10 | 0.00 | 0.00 | 0.00 |
| + race | 60 | 0.00 | 0.02 | 0.05 |
| + gender | 116 | 0.01 | 0.04 | 0.16 |
| + payer_code | 1,031 | 0.27 | 1.21 | 2.76 |
| + admission_type_id | 2,665 | 1.10 | 3.93 | 7.38 |
| + admission_source_id | 4,994 | 2.81 | 8.05 | 13.38 |

With all six columns, 2.81% of patients (about 2,000 people) are unique even though names and IDs are gone.

### Leaving one QI out (starting from all six, 2.81% unique)

| Column dropped | Unique (%) | Fall in unique (points) |
|---|---:|---:|
| age | 0.64 | 2.17 |
| payer_code | 0.70 | 2.11 |
| race | 0.97 | 1.84 |
| admission_source_id | 1.10 | 1.71 |
| admission_type_id | 1.23 | 1.58 |
| gender | 1.64 | 1.17 |

Every column lowers the risk a lot when removed, so none of them is harmless.

### Rare values (fewer than 10 patients)

| Column | Rare values (patients) |
|---|---|
| payer_code | FR (1) |
| admission_type_id | 4 (9) |
| admission_source_id | 10 (7), 22 (4), 14 (2), 25 (2), 11 (1), 13 (1) |

These rare codes single out patients on their own, which matches the note in `docs/data_notes.md`.

### Data size

| Patients (seed 42 sample) | Unique (%) | Class < 5 (%) |
|---:|---:|---:|
| 10,000 | 10.48 | 24.75 |
| 40,000 | 4.20 | 11.28 |
| 71,515 (full) | 2.81 | 8.05 |

Smaller data sets are riskier because there are fewer people to hide among. This matters for the
10k experiments: k-anonymity will need more generalisation there to reach the same k.

### Decision: final QI list

Keep all six candidate columns as quasi-identifiers:

`age, race, gender, payer_code, admission_type_id, admission_source_id`

Reasons: each column raises the unique share when added, each one removes at least 1.17 points of
uniqueness when dropped, and three of them contain rare values. These are also the kind of facts an
attacker could learn from outside the hospital (age, race, sex, insurer, how the patient arrived).

Direct identifiers `encounter_id` and `patient_nbr` are removed from every released view.
All other columns are treated as sensitive or analytic attributes and are not generalised.

## 2. Analysis queries

Every approach answers the same 12 queries on the same data. The answer from the raw cleaned data is the
true answer. "30-day readmission" means `readmitted = "<30"`.

| ID | Query | Grouped by | Groups | Answer type | Why it is in the set |
|---|---|---|---:|---|---|
| Q1 | 30-day readmission rate, all patients | none | 1 | rate | Headline number, large group |
| Q2 | 30-day readmission rate by age band | age | 10 | rate | QI grouping, the study's headline example |
| Q3 | Patient count by age band | age | 10 | count | Simple QI count, includes small band [0-10) |
| Q4 | Patient count by race and gender | race, gender | 12 | count | Two QIs crossed, smaller cells |
| Q5 | 30-day readmission rate by admission type | admission_type_id | 8 | rate | QI with rare values (types 4 and 7) |
| Q6 | Patient count by payer code | payer_code | 18 | count | Many groups, one with 1 patient |
| Q7 | Mean days in hospital by age band | age | 10 | mean | Numeric attribute over a QI |
| Q8 | Mean number of medications by gender | gender | 2 | mean | Numeric attribute, few large groups |
| Q9 | 30-day readmission rate by A1C result | A1Cresult | 4 | rate | Sensitive grouping, includes "None" |
| Q10 | Patient count by primary diagnosis group | diag_1 group | 9 | count | Sensitive grouping |
| Q11 | Share of patients on insulin by race | race | 6 | rate | Medication over a QI |
| Q12 | Mean prior inpatient visits by readmission class | readmitted | 3 | mean | Sensitive grouping, numeric |

Notes on the definitions:

- Q9: A1C groups are `None`, `Norm`, `>7`, `>8`. "None" means the test was not done and stays a group.
- Q10: `diag_1` ICD-9 codes are mapped to 9 groups, as in the original dataset paper (Strack et al., 2014):
  Circulatory (390-459, 785), Respiratory (460-519, 786), Digestive (520-579, 787), Diabetes (250.xx),
  Injury (800-999), Musculoskeletal (710-739), Genitourinary (580-629, 788), Neoplasms (140-239),
  Other (everything else, including V and E codes and missing).
- Q11: "on insulin" means `insulin` is not `No` (so `Steady`, `Up` or `Down`).
- Mean queries use fixed public bounds so differential privacy can limit each patient's effect.
  Values are clipped to these bounds before the mean is computed:

| Column | Bounds | Source of bound |
|---|---|---|
| time_in_hospital | 1 to 14 | Dataset definition (stays of 1-14 days) |
| num_medications | 0 to 100 | Chosen round number, not read from the data |
| number_inpatient | 0 to 20 | Chosen round number, not read from the data |

### Mix of queries

- Q1 has no grouping.
- Q2 to Q8 and Q11 group by quasi-identifiers. k-anonymity changes these columns, so we expect error here.
- Q9, Q10 and Q12 group only by sensitive columns. k-anonymity leaves these columns as they are, and our
  Mondrian suppresses no records, so these answers are exact. Differential privacy adds noise to all 12.

## 3. How each approach answers the queries

| Approach | Who uses it | How the queries are answered |
|---|---|---|
| Raw data | Clinician, admin | Directly on the raw collection. These are the true answers. |
| Masking only | No role (comparison) | Directly on the masked view. QIs are unchanged, so answers equal the raw answers. |
| k-anonymity (Mondrian) | Analyst | On the k-anonymous collection. A generalised value (for example age `[40-60)`) is spread evenly across the original groups it covers. |
| Differential privacy (Laplace) | External researcher | Only from the stored DP answers, computed in advance by `privacy/dp_service.py`. Counts get Laplace noise; rates are noisy count / noisy count; means are noisy clipped sum / noisy count. |
| Tiered views (proposed) | All three roles | Each role uses its tier: clinician raw data, analyst k-anonymous data, researcher DP answers. |

## 4. Measuring error

For each query and each group:

```
relative error = |approximate answer - true answer| / |true answer|
```

The error for one query is reported in two ways:

- Weighted relative error (main measure in the report): the average over the query's groups, with each group
  weighted by its number of patients.
- Plain mean relative error: every group counts the same.

The plain mean was our first plan. We added the weighted error after the first results, because groups with only
one or a few patients controlled the plain mean. If a true answer is 0 (for example, Q5 admission type 7 has no
30-day readmissions), that group is left out of both averages and reported on its own with its absolute error.

Settings used in the experiments:

- k = 2, 5, 10, 25, 50
- epsilon = 0.1, 0.5, 1, 2, 5, with each DP run repeated 5 times (seeds 0 to 4) and the mean error reported
- Data sizes: 10k, 40k and the full cleaned set (samples drawn with seed 42)

Privacy budget: epsilon is the total for the whole release of 12 answers, because a researcher receives all of
them together and budgets add up. Each query gets epsilon / 12. A rate or a mean splits its share in half between
its numerator (count or clipped sum) and its denominator (count). Groups inside one query do not overlap, so each
group uses the query's full share. Code: `privacy/queries.py` and `privacy/dp_service.py`.
