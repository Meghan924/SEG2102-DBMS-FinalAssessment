# Data

Dataset: Diabetes 130-US Hospitals for Years 1999-2008
Source: UCI Machine Learning Repository
https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008

Download the dataset from UCI and place `diabetic_data.csv` and `IDS_mapping.csv` in this folder.

The scripts then create these files here (see the main README for the order):

| File | Made by |
|---|---|
| `clean_full.csv`, `sample_10k.csv`, `sample_40k.csv` | `experiments/prepare_data.py` |
| `kanon/patients_k{k}_{size}.csv` (15 files) | `privacy/mondrian.py` |

Nothing in this folder is committed to the repository: it holds patient-level records.
