# Data notes

Dataset: Diabetes 130-US Hospitals for Years 1999-2008 (UCI)
Rows: 101,766 encounters, 50 columns
Distinct patients: 71,518

## Column groups

Direct identifiers (removed in every released view):
- encounter_id
- patient_nbr

Quasi-identifiers (all six confirmed by the Phase 1 uniqueness check, see docs/analysis_queries.md):
- age (already in 10-year bands)
- race (about 2% missing, treat as "Unknown")
- gender
- payer_code (about 40% missing, treat as "Unknown")
- admission_type_id
- admission_source_id

Sensitive attributes:
- diag_1, diag_2, diag_3
- medication columns (metformin, insulin and others)
- A1Cresult, max_glu_serum
- readmitted

## Cleaning decisions

- Keep only the first encounter per patient (lowest encounter_id per patient_nbr), so each person appears once: 101,766 encounters become 71,518 patients.
- Read the CSV with na_values="?" and keep_default_na=False. "None" in A1Cresult and max_glu_serum means the test was not done, not missing data.
- Drop weight (about 97% missing).
- Drop the 3 rows where gender is "Unknown/Invalid" (keep only Male and Female): 71,518 patients become 71,515. This is the cleaned set used in every experiment.
- Treat missing race and payer_code as "Unknown".

## Notes for Phase 1

- Some admission_source_id values appear only once or twice. These rare values are the main re-identification risk.
- The age distribution is skewed towards older patients; [0-10) has only 161 encounters.