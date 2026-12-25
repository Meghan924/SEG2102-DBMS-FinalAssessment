# Role-Based Privacy Views for Patient Records in MongoDB

SEG2102 Database Management Systems, Final Assessment (Sunway University).
Group: Tan Kok Feng, Wong Wen Ru, Wong Yu Xuan.

The "Member" labels at the top of the code files show who worked on each part:

- Member A, Wong Wen Ru: research and documentation (literature review, report formatting, this README)
- Member B, Tan Kok Feng: data preparation, MongoDB and MySQL databases, access tests
- Member C, Wong Yu Xuan: k-anonymity, differential privacy, linkage attack, accuracy and speed tests, charts

This project tests how a hospital database can give each user role only the view of patient records it needs.
Three roles read the same data in three different forms:

| Role | What it can read | Privacy method |
|---|---|---|
| clinician | raw patient records | none (authorised for direct care) |
| analyst | k-anonymous copy, no IDs | Mondrian k-anonymity on six quasi-identifiers |
| researcher | answers to 12 fixed queries only | Laplace differential privacy |

A masked view (IDs removed only) is built as a comparison. Everything runs in MongoDB, with MySQL as a relational
baseline. Each approach is measured for re-identification risk (linkage attack), query error, access control and speed.

A 9-minute [demo video](https://youtu.be/juvuo2CVIsw) shows the code running and the results.

## Repository layout

| Folder | Contents |
|---|---|
| `experiments/` | data preparation, linkage attack, query error, access-control tests, benchmark, charts, tables |
| `privacy/` | Mondrian k-anonymity, the differential privacy service, the 12 analysis queries |
| `mongodb/` | MongoDB admin user, data loader with `$jsonSchema` validation, masked views, roles and users |
| `mysql/` | MySQL baseline: admin user, loader with CHECK constraints, masked views, roles and users |
| `notebooks/` | data exploration and the uniqueness check |
| `docs/` | access matrix (roles and the 18 access tests), the 12 analysis queries, data notes, run screenshots in `docs/evidence/` |
| `results/` | every result as CSV, and the charts in `results/charts/` |
| `data/` | the dataset goes here (not in the repository, see setup step 3) |

No patient data is in this repository. `data/` is ignored by git, and every file in `results/` holds aggregates
only (counts, percentages, errors, timings).

## What you need

- Windows 10 or 11, PowerShell
- Git
- Python 3.12 (`python --version` should print `Python 3.12.x`)
- VS Code with the Python and Jupyter extensions, to run the notebook in step 2
- MongoDB Community Server 9.0, running as a Windows service on `localhost:27017`
- MySQL Server 26.10, running on `localhost:3306`, with an account that can create databases and users (for example `root`)
- About 2 GB of free disk space

We used Python 3.12.3, MongoDB 9.0.8 and MySQL 26.10.0 on a laptop with an Intel Core i5-1335U and 16 GB RAM.

## Setup (once)

All commands are run in PowerShell from the repository folder.

**1. Get the code**

```powershell
git clone https://github.com/Meghan924/SEG2102-DBMS-FinalAssessment.git
cd SEG2102-DBMS-FinalAssessment
```

**2. Create the virtual environment and install the packages**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If `python --version` shows another version, use `py -3.12 -m venv .venv` for the first line. The environment does not
need to be activated, because every command below calls `.venv\Scripts\python.exe` directly.

**3. Download the dataset**

Download "Diabetes 130-US Hospitals for Years 1999-2008" from the UCI Machine Learning Repository:
https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008

Unzip it and put `diabetic_data.csv` and `IDS_mapping.csv` directly in the `data/` folder, not in a subfolder. This
should print `True` twice:

```powershell
Test-Path data\diabetic_data.csv, data\IDS_mapping.csv
```

**4. Create the `.env` file with the database logins**

```powershell
Copy-Item .env.example .env
notepad .env
```

Fill in a password for every login. `MYSQL_USER` and `MYSQL_PASSWORD` are your existing MySQL account (for example
`root`). The other logins do not exist yet: the scripts create them with the passwords you write here. If your MySQL
does not use port 3306, change `MYSQL_PORT`. `.env` is ignored by git, so the passwords never reach the repository.

Leave the user names as they are. For the new passwords use letters and digits only, because a space, a quote or a
`#` can be misread in a `.env` file. If your MySQL server has a password policy, the three role passwords and the admin
password must also meet it; in that case add a symbol such as `!` or `_`.

**5. Create the MongoDB admin user (authentication still off)**

A fresh MongoDB install lets anyone connect without a login. While it is still open, create the one admin user the
project uses. The name and password come from `MONGO_ADMIN_USER` and `MONGO_ADMIN_PASSWORD` in `.env`.

```powershell
.venv\Scripts\python.exe mongodb\create_admin.py
```

Expected output: `Created user hp_admin in database admin with roles [{'role': 'dbOwner', 'db': 'hospital_privacy'}]`
(with your admin name). The user is stored in MongoDB's `admin` database but only has `dbOwner` on `hospital_privacy`:
it can load data and create views, roles and users there, and nothing on any other database. The password is never
printed. If the user already exists and authentication is still off, the script prints
`User hp_admin already exists, nothing changed`.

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
from machine to machine). Step 10 takes about 20 minutes and step 6 about 5 minutes, because it loads 19 MySQL tables.
The other steps take from a few seconds to about three minutes.

**Running it again.** The setup is done only once. On a computer where it is already finished, skip setup steps 1 to 6,
run setup step 7 to check the logins, and start from step 1 below. Do not repeat setup steps 5 and 6: with authentication
on, `create_admin.py` stops with `Command createUser requires authentication`, and step 6 would replace the backup of
`mongod.cfg`.

**The result files are overwritten.** The steps write to the same files in `results/` that are in this repository. The
privacy and accuracy numbers come out the same, but the timings are replaced by the ones from your computer. To
put back the files behind the report, run:

```powershell
git restore results
```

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
| `charts/privacy_utility_tradeoff.png` | risk against error for each k | Fig. 6 |
| `results/query_latency.csv`, `results/build_times.csv`, `charts/performance.png` | query time and load time | Fig. 5 |
| `results/table_access_tests.csv` | the 18 access tests in both databases (printed as Table A) | Table XI |
| `results/table_tiered_summary.csv` | each role's release at k = 10 and epsilon = 1 (printed as Table B) | Table XII |

### Main results (full data set, 71,515 patients; 10,000-patient sample in brackets)

From `results/table_tiered_summary.csv`, `results/access_tests.csv`, `results/query_latency.csv` and
`results/build_times.csv`:

| Role | Release | Expected linkage success | Attribute disclosure | Query error | Median query time, MongoDB / MySQL |
|---|---|---|---|---|---|
| clinician | raw data | IDs shown (authorised) | IDs shown (authorised) | 0 (exact) | 224.4 / 125.5 ms |
| analyst | k-anonymous, k = 10 | 1.75% (3.97%) | 0.1% (0.0%) | 4.3% (6.8%) | 440.2 / 449.5 ms |
| researcher | DP answers, epsilon = 1 | no rows released | no rows released | 1.6% (10.3%) | 8.8 / 5.5 ms |
| comparison | masked view (IDs removed) | 6.10% (20.65%) | 4.6% (17.3%) | 0 (exact) | 223.7 / 136.1 ms |

- Access control: every test passed, 17 of 17 in MongoDB (T17 is MySQL only) and 18 of 18 in MySQL.
- All 576 benchmark answer sets returned by the databases matched the Python results.
- Loading the full raw data took 9.1 s in MongoDB and 21.2 s in MySQL.

Two sets of numbers in the report are worked out from these files and not stored on their own:

- The exact linkage success of the masked view over all patients (20.17%, 9.66% and 6.98%) is `classes` divided by
  `rows` in `results/uniqueness_by_size.csv`. Each group of identical patients adds up to one correct guess.
- The build time of a release or of the whole tiered design is the sum of its `median_s` rows in
  `results/build_times.csv`: computing the release in Python, then loading it.

![Linkage risk](results/charts/linkage_risk.png)
![Query error](results/charts/query_error.png)
![Privacy-utility trade-off](results/charts/privacy_utility_tradeoff.png)
![Performance](results/charts/performance.png)

## Execution evidence

Setup step 7 and steps 1 to 11 were run on 18 December 2026 from commit `0229e16`, following this README in VS Code
(Windows PowerShell terminal, and the notebook for step 2). Setup steps 1 to 6 had been done earlier on the same
computer, so the MySQL admin script reports that its user already exists. The screenshots in `docs/evidence/` show each
command and its output, and the terminal prompt shows the date and time. Next to each terminal screenshot is a text copy
of the same output (`.txt`), saved by the command itself. The CSV files in `results/` are the ones this run produced.

Changes since that run: on 23 and 24 December the four result charts were redrawn from the same CSV files to fit one
report column, comments and documents were corrected, an optional `MYSQL_PORT` setting was added, and `tables.py` no
longer stops when its output is sent to a file that cannot store the letter ε. The methods and the CSV results did
not change.

| Step | Script | Screenshot | Output text | Results it produced |
|---|---|---|---|---|
| Setup 7 | `test_connection.py` | [01_environment.png](docs/evidence/01_environment.png) | [01_environment.txt](docs/evidence/01_environment.txt) | software versions |
| 1 | `experiments/prepare_data.py` | [02_prepare_data.png](docs/evidence/02_prepare_data.png) | [02_prepare_data.txt](docs/evidence/02_prepare_data.txt) | `data/` (not committed) |
| 2 | `notebooks/02_uniqueness_check.ipynb` | [03_uniqueness_notebook.png](docs/evidence/03_uniqueness_notebook.png) to [\_9](docs/evidence/03_uniqueness_notebook_9.png) | (in the screenshots) | `results/uniqueness_*.csv`, two charts |
| 3 | `privacy/mondrian.py` | [04_mondrian.png](docs/evidence/04_mondrian.png) | [04_mondrian.txt](docs/evidence/04_mondrian.txt) | `results/kanon_summary.csv` |
| 4 | `privacy/dp_service.py` | [05_dp_service.png](docs/evidence/05_dp_service.png) | [05_dp_service.txt](docs/evidence/05_dp_service.txt) | `results/dp_answers_*.csv`, `results/dp_summary.csv` |
| 5 | `mongodb/load_data.py` | [06_mongodb_load.png](docs/evidence/06_mongodb_load.png) | [06_mongodb_load.txt](docs/evidence/06_mongodb_load.txt) | MongoDB collections |
| 5 | `mongodb/load_dp_answers.py` | [07_mongodb_dp_answers.png](docs/evidence/07_mongodb_dp_answers.png) | [07_mongodb_dp_answers.txt](docs/evidence/07_mongodb_dp_answers.txt) | MongoDB `dp_answers` |
| 5 | `mongodb/setup_roles.py` | [08_mongodb_roles.png](docs/evidence/08_mongodb_roles.png) | [08_mongodb_roles.txt](docs/evidence/08_mongodb_roles.txt) | MongoDB views, roles, users |
| 6 | `mysql/mysql_create_admin.py` | [09_mysql_admin.png](docs/evidence/09_mysql_admin.png) | [09_mysql_admin.txt](docs/evidence/09_mysql_admin.txt) | MySQL admin user |
| 6 | `mysql/mysql_load_data.py` | [10_mysql_load.png](docs/evidence/10_mysql_load.png) | [10_mysql_load.txt](docs/evidence/10_mysql_load.txt) | MySQL tables |
| 6 | `mysql/mysql_setup_roles.py` | [11_mysql_roles.png](docs/evidence/11_mysql_roles.png) | [11_mysql_roles.txt](docs/evidence/11_mysql_roles.txt) | MySQL views, roles, users |
| 7 | `experiments/linkage_attack.py` | [12_linkage_attack.png](docs/evidence/12_linkage_attack.png) | [12_linkage_attack.txt](docs/evidence/12_linkage_attack.txt) | `results/linkage_attack.csv` |
| 8 | `experiments/utility.py` | [13_utility.png](docs/evidence/13_utility.png) | [13_utility.txt](docs/evidence/13_utility.txt) | `results/utility_*.csv`, `results/true_answers.csv` |
| 9 | `experiments/access_tests.py` | [14_access_tests.png](docs/evidence/14_access_tests.png) | [14_access_tests.txt](docs/evidence/14_access_tests.txt) | `results/access_tests.csv` |
| 10 | `experiments/benchmark.py` | [15_benchmark.png](docs/evidence/15_benchmark.png), [15_benchmark_2.png](docs/evidence/15_benchmark_2.png) | [15_benchmark.txt](docs/evidence/15_benchmark.txt) | `results/query_latency.csv`, `results/build_times.csv`, `results/benchmark_setup.csv` |
| 11 | `experiments/charts.py` | [16_charts.png](docs/evidence/16_charts.png) | [16_charts.txt](docs/evidence/16_charts.txt) | `results/charts/*.png` |
| 11 | `experiments/tables.py` | [17_tables.png](docs/evidence/17_tables.png) | [17_tables.txt](docs/evidence/17_tables.txt) | `results/table_*.csv` |

Every random step uses a fixed seed, so running the steps again gives the same results; only the timings differ
between runs and machines. In this run every result except the timing columns came out identical to the
previous run.

### Demo video

[Watch the demo video on YouTube (9 minutes)](https://youtu.be/juvuo2CVIsw)

The video shows setup step 7 and steps 1 to 11, run on 25 December 2026 from a new clone of commit `dbbc60e`. The packages, dataset, `.env` file and database logins were set up before recording. The waiting parts are sped up, and the terminal prompt shows the date and time. Apart from the timings and the run date, the results are the same as the files in `results/`.
