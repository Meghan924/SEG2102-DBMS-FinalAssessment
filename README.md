# Role-Based Privacy Views for Patient Records in MongoDB

SEG2102 Database Management Systems, Final Assessment (Sunway University).
Group: Tan Kok Feng, Wong Wen Ru, Wong Yu Xuan.

This project tests how a hospital database can give each user role only the view of patient records it needs.
Three roles read the same data in three different forms:

| Role | What it can read | Privacy method |
|---|---|---|
| clinician | raw patient records | none (authorised for direct care) |
| analyst | k-anonymous copy, no IDs | Mondrian k-anonymity on six quasi-identifiers |
| researcher | answers to 12 fixed queries only | Laplace differential privacy |

A masked view (IDs removed only) is built as a comparison. Everything runs in MongoDB, with MySQL as a relational
baseline. Each approach is measured for re-identification risk (linkage attack), query error, access control and speed.

## Repository layout

| Folder | Contents |
|---|---|
| `experiments/` | data preparation, linkage attack, query error, access-control tests, benchmark, charts, tables |
| `privacy/` | Mondrian k-anonymity, the differential privacy service, the 12 analysis queries |
| `mongodb/` | MongoDB admin user, data loader with `$jsonSchema` validation, masked views, roles and users |
| `mysql/` | MySQL baseline: admin user, loader with CHECK constraints, masked views, roles and users |
| `notebooks/` | data exploration and the uniqueness check |
| `docs/` | access matrix (roles and the 18 access tests), the 12 analysis queries, data notes |
| `results/` | every result as CSV, and the charts in `results/charts/` |
| `data/` | the dataset goes here (not in the repository, see step 3) |

No patient data is in this repository. `data/` is ignored by git, and every file in `results/` holds aggregates
only (counts, percentages, errors, timings).

## What you need

- Windows 10 or 11, PowerShell
- Python 3.12
- MongoDB Community Server 9.0, running as a Windows service on `localhost:27017`
- MySQL Server 26.10, running on `localhost:3306`, with an account that can create databases and users (for example `root`)
- About 2 GB of free disk space

We used Python 3.12.3, MongoDB 9.0.8 and MySQL 26.10.0 on a laptop with an Intel Core i5-1335U and 16 GB RAM.

## Setup (once)

All commands are run in PowerShell from the repository folder.

**1. Get the code**

```powershell
git clone <repository URL>
cd SEG2102-DBMS-FinalAssessment
```

**2. Create the virtual environment and install the packages**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**3. Download the dataset**

Download "Diabetes 130-US Hospitals for Years 1999-2008" from the UCI Machine Learning Repository:
https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008

Unzip it and put `diabetic_data.csv` and `IDS_mapping.csv` in the `data/` folder.

**4. Create the `.env` file with the database logins**

```powershell
Copy-Item .env.example .env
notepad .env
```

Fill in a password for every login. `MYSQL_USER` and `MYSQL_PASSWORD` are your existing MySQL account (for example
`root`). The other logins do not exist yet: the scripts create them with the passwords you write here. `.env` is
ignored by git, so the passwords never reach the repository.

**5. Create the MongoDB admin user (authentication still off)**

A fresh MongoDB install lets anyone connect without a login. While it is still open, create the one admin user the
project uses. The name and password come from `MONGO_ADMIN_USER` and `MONGO_ADMIN_PASSWORD` in `.env`.

```powershell
.venv\Scripts\python.exe mongodb\create_admin.py
```

Expected output: `Created user hp_admin in database admin with roles [{'role': 'dbOwner', 'db': 'hospital_privacy'}]`
(with your admin name). The user is stored in MongoDB's `admin` database but only has `dbOwner` on `hospital_privacy`:
it can load data and create views, roles and users there, and nothing on any other database. The password is never
printed. If the user already exists, the script prints `User hp_admin already exists, nothing changed`.

This step has to come before step 6. Once authentication is on, no one can create the first user without logging in.

**6. Switch on MongoDB authentication**

MongoDB reads its settings from `mongod.cfg` in its install folder. With MongoDB 9.0 that is
`C:\Program Files\MongoDB\Server\9.0\bin\mongod.cfg` (change `9.0` if your version is different). Windows only lets an
administrator change files in `Program Files`. If you edit the file in Notepad without admin rights it will not save,
so use an administrator PowerShell:

1. Open the Start menu, type `PowerShell`, right-click **Windows PowerShell** and choose **Run as administrator**.

2. Keep a backup of the file, then turn the commented line `#security:` into the security setting:

   ```powershell
   $cfg = "C:\Program Files\MongoDB\Server\9.0\bin\mongod.cfg"
   Copy-Item $cfg "$cfg.bak"
   (Get-Content $cfg) -replace '^#security:$', "security:`n  authorization: enabled" | Set-Content $cfg
   ```

3. Check the change. This should print the two new lines:

   ```powershell
   Select-String -Path $cfg -Pattern "security:" -Context 0,1
   ```

   Expected output (the line numbers may differ):

   ```
   > C:\Program Files\MongoDB\Server\9.0\bin\mongod.cfg:22:security:
     C:\Program Files\MongoDB\Server\9.0\bin\mongod.cfg:23:  authorization: enabled
   ```

   If nothing is printed, your file has no `#security:` line. Open it as administrator
   (`notepad $cfg` in the same window) and add these two lines at the end, with two spaces before `authorization`
   and no tabs:

   ```yaml
   security:
     authorization: enabled
   ```

4. Restart the MongoDB service so it reads the new setting, and check that it is running again:

   ```powershell
   Restart-Service MongoDB
   Get-Service MongoDB
   ```

   Expected output: the MongoDB service with status `Running`.

5. Close the administrator window and go back to your normal PowerShell in the repository folder. Check that a
   connection without a login is now refused:

   ```powershell
   .venv\Scripts\python.exe -c "from pymongo import MongoClient; MongoClient('mongodb://localhost:27017').hospital_privacy.list_collection_names()"
   ```

   Expected result: an error whose last line is
   `pymongo.errors.OperationFailure: Command listCollections requires authentication, ... 'code': 13, 'codeName': 'Unauthorized'}`.
   That error means authentication is on. If the command prints nothing, MongoDB is still open: check steps 2 to 4.

From now on every MongoDB connection needs a login. The project scripts log in as the admin user or as the
clinician, analyst and researcher users, which are created in run step 5. To undo this, copy `mongod.cfg.bak` back
over `mongod.cfg` and restart the service.

**7. Check that both databases can be reached**

```powershell
.venv\Scripts\python.exe test_connection.py
```

Expected output: the MongoDB and MySQL versions, then `MySQL database hospital_privacy is ready`. This logs in to
MongoDB as the admin user, so it only works after step 5. It also creates the MySQL database `hospital_privacy`.

## Running the project

Run the steps in this order, from the repository folder. Each script prints a summary of what it did and saves its
results. Every random step uses a fixed seed, so the same results come out on every run (only the timings change
from machine to machine).

**Step 1. Clean the data and draw the samples**

```powershell
.venv\Scripts\python.exe experiments\prepare_data.py
```

Keeps the first encounter of each patient, drops 3 rows with unknown gender (71,515 patients left, rules in
`docs/data_notes.md`) and saves the full set plus random samples of 10,000 and 40,000 patients (seed 42) to `data/`.

**Step 2. Uniqueness check (notebook)**

Open `notebooks/02_uniqueness_check.ipynb` in VS Code, choose the `.venv` kernel and click Run All. It shows how many
patients are unique on the six quasi-identifiers and saves `results/uniqueness_*.csv` and two charts.
(`notebooks/01_explore.ipynb` is the first look at the data and is optional.)

**Step 3. Build the k-anonymous releases**

```powershell
.venv\Scripts\python.exe privacy\mondrian.py
```

Mondrian k-anonymity for k = 2, 5, 10, 25 and 50 on each data size (15 releases), saved to `data/kanon/`.
Prints the number of classes, smallest class and information loss of each release; summary in
`results/kanon_summary.csv`.

**Step 4. Compute the differentially private answers**

```powershell
.venv\Scripts\python.exe privacy\dp_service.py
```

Answers the 12 queries with Laplace noise for epsilon = 0.1, 0.5, 1, 2 and 5 (total budget for the 12 queries),
5 seeds each. Saves `results/dp_answers_*.csv` and `results/dp_summary.csv`.

**Step 5. Load MongoDB and set up the roles**

```powershell
.venv\Scripts\python.exe mongodb\load_data.py
.venv\Scripts\python.exe mongodb\load_dp_answers.py
.venv\Scripts\python.exe mongodb\setup_roles.py
```

Loads the raw and k-anonymous collections with `$jsonSchema` validators and shows that a bad document is refused.
Then loads the DP answers, builds the masked views, the three read-only roles and their users, and shows that a read
without login is refused. These scripts drop and rebuild what they create, so they can be run again safely.

**Step 6. Load MySQL and set up the roles**

```powershell
.venv\Scripts\python.exe mysql\mysql_create_admin.py
.venv\Scripts\python.exe mysql\mysql_load_data.py
.venv\Scripts\python.exe mysql\mysql_setup_roles.py
```

The same design in MySQL: CHECK constraints, masked views with `SQL SECURITY DEFINER`, SELECT-only roles and users.

**Step 7. Linkage attack (privacy risk)**

```powershell
.venv\Scripts\python.exe experiments\linkage_attack.py
```

An attacker who knows the six quasi-identifiers of 1,000 target patients (seed 7) tries to find them in the masked
view and in each k-anonymous release. Saves `results/linkage_attack.csv`.

**Step 8. Query error (utility)**

```powershell
.venv\Scripts\python.exe experiments\utility.py
```

Compares the answers of the 12 queries on every release with the answers on the raw data. Saves
`results/true_answers.csv`, `results/utility_group_errors.csv` and `results/utility_query_errors.csv`.

**Step 9. Access-control tests**

```powershell
.venv\Scripts\python.exe experiments\access_tests.py
```

Runs the 18 tests in `docs/access_matrix.md` against both databases, logged in as each role, and prints PASS or
FAIL for each. Temporary test users are created and removed by the script. Saves `results/access_tests.csv`.

**Step 10. Benchmark (about 20 minutes)**

```powershell
.venv\Scripts\python.exe experiments\benchmark.py
```

Times the 12 queries on every release in both databases (1 warm-up run, then the median of 5 runs, each role with
its own login) and checks every answer against the Python results. Also times loading and view creation in separate
`bench_` copies, which are removed at the end. Close other programs first so the timings are not disturbed. Saves
`results/query_latency.csv`, `results/build_times.csv` and `results/benchmark_setup.csv`.

**Step 11. Charts and tables**

```powershell
.venv\Scripts\python.exe experiments\charts.py
.venv\Scripts\python.exe experiments\tables.py
```

Draws the four result charts from the CSV files and builds the two report tables.

## Results

| File | What it holds | In the report |
|---|---|---|
| `results/uniqueness_*.csv`, `charts/uniqueness_*.png` | patients unique on the quasi-identifiers | Methodology |
| `results/linkage_attack.csv`, `charts/linkage_risk.png` | linkage success and attribute disclosure per release | Fig. 3 |
| `results/utility_query_errors.csv`, `charts/query_error.png` | query error per k and per epsilon | Fig. 4 |
| `charts/privacy_utility_tradeoff.png` | risk against error for each k | Fig. 5 |
| `results/query_latency.csv`, `results/build_times.csv`, `charts/performance.png` | query time and load time | Fig. 6 |
| `results/table_access_tests.csv` | the 18 access tests in both databases | Table A |
| `results/table_tiered_summary.csv` | each role's release at k = 10 and epsilon = 1 | Table B |
