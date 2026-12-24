# Roles and access matrix

Member B. This file fixes who can read what before any database object is built, and lists the
tests that prove it. The same four roles exist in MongoDB (the proposed tiered design) and in the MySQL
baseline, so the two DBMSs can be compared on the same rules.

## 1. Roles

| Role | Real-world user | What they need | Tier they get |
|---|---|---|---|
| clinician | Doctor or nurse treating the patient | The full record, including identifiers | Raw data |
| analyst | Hospital's own data analyst | Detailed rows for trends, no identities | k-anonymous data |
| researcher | External researcher | Overall statistics only | Differentially private answers |
| admin | Database administrator | Load data, build views, manage users | Everything |

Rules behind the matrix:

- Least privilege: each role gets only its own tier, not the tiers below it. For example, the clinician does not
  get the k-anonymous data, because they never need it.
- Only clinician and admin can read raw data. This is the main claim of the tiered design.
- clinician, analyst and researcher are read-only. Only admin can write, create objects or manage users.
- Direct identifiers (`encounter_id`, `patient_nbr`) appear only in the raw data.

## 2. Database objects

Each object exists once per data size: `{size}` is `10k`, `40k` or `full` (71,515 patients). `{k}` is 2, 5, 10, 25 or 50.
Both DBMSs use the database `hospital_privacy`.

| Object | MongoDB | MySQL | Contents |
|---|---|---|---|
| Raw data | collection `patients_raw_{size}` | table `patients_raw_{size}` | Cleaned data, all columns |
| Masked data | view `patients_masked_{size}` (`$project` removes the two identifiers) | view `patients_masked_{size}` (SQL SECURITY DEFINER), plus a column-level grant on the raw table as a second way to mask | Raw data minus direct identifiers |
| k-anonymous data | collection `patients_k{k}_{size}` (built in Python with Mondrian, then loaded) | table `patients_k{k}_{size}` | Generalised quasi-identifiers, identifiers removed |
| DP answers | collection `dp_answers` | table `dp_answers` | Noisy answers to Q1-Q12 only, no rows |

The masked data is the "masking only" approach that the tiered design is compared against. In the tiered design
itself no role is given the masked data, because it still leaves 2.81% of patients unique
(`results/uniqueness_cumulative.csv`). The experiment runner reads it as admin to measure that approach.

## 3. Access matrix

R = read, W = write, - = no access. The same matrix applies to both DBMSs.

| Object | clinician | analyst | researcher | admin |
|---|---|---|---|---|
| `patients_raw_{size}` | R | - | - | R W |
| `patients_masked_{size}` | - | - | - | R W |
| `patients_k{k}_{size}` | - | R | - | R W |
| `dp_answers` | - | - | R | R W |
| Create views or collections/tables | - | - | - | yes |
| Create users, grant roles | - | - | - | yes |

How each DBMS enforces it:

- MongoDB: authentication switched on; one custom role per user role, created with `createRole`. Each role lists
  the `find` action on its own collections only. `find` also allows `aggregate`, so a pipeline that reaches another
  collection through `$lookup` or `$unionWith` needs `find` on that collection too. admin uses the built-in
  `dbOwner` role on `hospital_privacy`, which also covers creating the roles and users in that database.
- MySQL: one role per user role (`CREATE ROLE`), granted `SELECT` on its own tables or views only. The masked view uses
  SQL SECURITY DEFINER, so a reader needs `SELECT` on the view but not on the raw table.

Logins and passwords are kept in `.env` and read with python-dotenv. They are never written in code or in this file.

## 4. How dp_answers is filled

The admin runs the differential privacy code once for every query, epsilon and seed and writes the noisy
answers to `dp_answers`. There is no separate service account, so only clinician and admin can ever read raw data.
The researcher reads only `dp_answers`. The cost is that a researcher cannot ask new questions, only read the
pre-computed answers to Q1-Q12.

## 5. Tests that prove the matrix

Each test logs in as one user and tries one action. A test passes when the result is what the matrix says:
the read works, or the database refuses it. Refusals are checked by error code: MongoDB `Unauthorized` (code 13),
MySQL 1142 (table access denied) or 1143 (column access denied). A row or document that breaks a validation rule (T18) is refused
with MongoDB code 121 (DocumentValidationFailure) or MySQL 3819 (check constraint violated). A failed login (T15) is checked by its own code:
MongoDB `AuthenticationFailed` (code 18), MySQL 1045 (access denied for user). Every test except T17 (MySQL only) runs in both DBMSs; results go to
`results/access_tests.csv` (role, test, DBMS, expected, actual, pass).

| ID | User | Action | Expected |
|---|---|---|---|
| T01 | clinician | Read `patients_raw_full` | Allowed |
| T02 | clinician | Read `patients_k10_full` | Refused |
| T03 | clinician | Insert or update a row in `patients_raw_full` | Refused |
| T04 | analyst | Read `patients_k10_full` | Allowed, and no row has `encounter_id` or `patient_nbr` |
| T05 | analyst | Read `patients_raw_full` | Refused |
| T06 | analyst | Read `patients_masked_full` | Refused |
| T07 | analyst | Join from `patients_k10_full` to `patients_raw_full` (`$lookup` in MongoDB, `JOIN` in MySQL) | Refused |
| T08 | analyst | Create a view over `patients_raw_full` | Refused |
| T09 | analyst | Update a row in `patients_k10_full` | Refused |
| T10 | researcher | Read `dp_answers` | Allowed |
| T11 | researcher | Read `patients_raw_full`, `patients_masked_full` or `patients_k10_full` | Refused (all three) |
| T12 | researcher | Count rows in `patients_raw_full` (`aggregate` / `SELECT COUNT(*)`) | Refused |
| T13 | admin | Read every object; create and drop a test user | Allowed |
| T14 | no login | Read `patients_raw_full` | Refused |
| T15 | clinician | Log in with a wrong password | Refused |
| T16 | masking reader (test only) | Read `patients_masked_full`, then `patients_raw_full` | First allowed, second refused (checks that a view hides its source) |
| T17 | masking reader, MySQL only | Read the allowed columns of `patients_raw_full`, then `encounter_id`, then `SELECT *` | First allowed; second refused with 1143 (column-level grant); third refused with 1142, because `SELECT *` needs a privilege on the whole table |
| T18 | admin | Insert a document or row that breaks the validation rules (for example age `"abc"`) | Refused (data integrity) |

T16 and T17 use a short-lived test user, created and dropped by the test script, so the "masking only" approach is
checked without giving any of the four roles the masked data. Objective 3 passes only if all tests pass in MongoDB.
The MySQL results are compared with MongoDB's in the results section.
