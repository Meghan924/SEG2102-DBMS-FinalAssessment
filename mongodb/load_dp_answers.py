"""Load the differential privacy answers into MongoDB's dp_answers collection (Phase 4).

Run as the admin after privacy/dp_service.py (decision 16 Dec: the admin pre-computes the answers).
dp_answers holds only noisy aggregate answers, no patient rows; it is the only collection the
researcher role can read. A $jsonSchema validator keeps it to that shape.

Run from the repo root:
    .venv\\Scripts\\python.exe mongodb\\load_dp_answers.py
"""

from pathlib import Path

import pandas as pd

from connect import admin_db

SIZES = ["10k", "40k", "full"]
RESULTS = Path(__file__).resolve().parent.parent / "results"

SCHEMA = {"$jsonSchema": {
    "bsonType": "object",
    "required": ["size", "query", "group", "epsilon", "seed", "answer"],
    "properties": {
        "_id": {"bsonType": "objectId"},
        "size": {"enum": SIZES},
        "query": {"enum": [f"Q{i}" for i in range(1, 13)]},
        "group": {"bsonType": "string"},
        "epsilon": {"bsonType": "double", "minimum": 0, "exclusiveMinimum": True},
        "seed": {"bsonType": "int", "minimum": 0},
        "answer": {"bsonType": "double"},
    },
    "additionalProperties": False,
}}


def main():
    db = admin_db()
    db.drop_collection("dp_answers")
    db.create_collection("dp_answers", validator=SCHEMA, validationLevel="strict", validationAction="error")
    for size in SIZES:
        # keep_default_na=False: the A1C group "None" is a value, not missing
        df = pd.read_csv(RESULTS / f"dp_answers_{size}.csv", dtype={"group": str}, keep_default_na=False)
        docs = [{"size": size, "query": r.query, "group": r.group, "epsilon": float(r.epsilon),
                 "seed": int(r.seed), "answer": float(r.answer)} for r in df.itertuples()]
        db["dp_answers"].insert_many(docs)
    # Counts read back from MongoDB
    for size in SIZES:
        print(f"dp_answers, size {size}: {db['dp_answers'].count_documents({'size': size})} answers")


if __name__ == "__main__":
    main()
