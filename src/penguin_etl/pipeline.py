"""ETL pipeline for the Palmer Penguins dataset.

Extract:   read penguins.csv
Transform: fix types, tidy text, drop duplicates, reject rows with no usable body mass,
           convert grams to kilograms, and average the mass by species and island
Load:      write the summary to a CSV in output/ (mounted from the host), and optionally
           to a MongoDB Atlas collection when the MONGODB_ATLAS_* variables are set

Run it with:  python -m penguin_etl.pipeline --input data/penguins.csv --output output/penguin_summary.csv
"""

import argparse
import json
import os
import time
from pathlib import Path

import pandas as pd

# Columns the rest of the pipeline relies on
EXPECTED_COLUMNS = [
    "species",
    "island",
    "bill_length_mm",
    "bill_depth_mm",
    "flipper_length_mm",
    "body_mass_g",
    "sex",
    "year",
]
NUMERIC_COLUMNS = ["bill_length_mm", "bill_depth_mm", "flipper_length_mm", "body_mass_g", "year"]
TEXT_COLUMNS = ["species", "island", "sex"]
SUMMARY_COLUMNS = ["species", "island", "penguins", "avg_body_mass_kg"]


# ---------- Extract ----------


def extract(path: Path) -> pd.DataFrame:
    """Read the raw penguins CSV and return it as a DataFrame.

    The file writes missing values as the text "NA", so those become real missing values.
    Raises FileNotFoundError if the file doesn't exist, and ValueError if a column is missing.
    """
    df = pd.read_csv(path, na_values=["NA", ""])

    missing = [col for col in EXPECTED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"{path} is missing columns: {missing}")

    return df[EXPECTED_COLUMNS]


# ---------- Transform ----------


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean the raw rows and split them into (kept, rejected).

    Rules, in order:
    1. Numbers: measurement columns become numeric. Text like "abc" becomes missing.
    2. Text: strip extra spaces, make sex lowercase, and fill a missing sex with "unknown".
    3. Duplicates: exact duplicate rows are dropped (each penguin counts once).
    4. Body mass: rows with a missing or non-positive body_mass_g are rejected,
       since the summary can't average a mass that isn't there.

    The rejected DataFrame has the original columns plus a "reason" column.
    """
    df = df.copy()

    for col in NUMERIC_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    for col in TEXT_COLUMNS:
        df[col] = df[col].astype("string").str.strip()
    df["sex"] = df["sex"].str.lower().fillna("unknown")

    is_duplicate = df.duplicated(keep="first")
    duplicates = df[is_duplicate].assign(reason="duplicate row")
    df = df[~is_duplicate]

    bad_mass = df["body_mass_g"].isna() | (df["body_mass_g"] <= 0)
    no_mass = df[bad_mass].assign(reason="missing or invalid body_mass_g")
    kept = df[~bad_mass].reset_index(drop=True)

    rejected = pd.concat([duplicates, no_mass]).reset_index(drop=True)
    return kept, rejected


def add_mass_kg(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of df with a new body_mass_kg column (grams / 1000)."""
    return df.assign(body_mass_kg=df["body_mass_g"] / 1000)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """Return one row per species and island: penguin count and average mass in kg (2 decimals)."""
    summary = (
        df.groupby(["species", "island"])
        .agg(penguins=("body_mass_kg", "size"), avg_body_mass_kg=("body_mass_kg", "mean"))
        .reset_index()
    )
    summary["avg_body_mass_kg"] = summary["avg_body_mass_kg"].round(2)
    return summary[SUMMARY_COLUMNS]


# ---------- Load ----------


def load(summary: pd.DataFrame, path: Path) -> None:
    """Write the summary to a CSV at path, creating the parent folder if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(path, index=False)


def get_atlas_settings() -> dict | None:
    """Return url, user, and password for MongoDB Atlas from the environment, or None if not set."""
    if not os.environ.get("MONGODB_ATLAS_URL"):
        return None
    return {
        "url": os.environ["MONGODB_ATLAS_URL"],
        "user": os.environ["MONGODB_ATLAS_USER"],
        "password": os.environ["MONGODB_ATLAS_PWD"],
        "database": os.environ.get("MONGODB_DATABASE", "penguins"),
        "collection": os.environ.get("MONGODB_COLLECTION", "summary"),
    }


def load_to_collection(summary: pd.DataFrame, collection) -> int:
    """Replace everything in a MongoDB collection with the summary rows. Returns rows written.

    Deleting first means running the pipeline twice doesn't double the documents.
    """
    records = summary.to_dict(orient="records")
    collection.delete_many({})
    if records:
        collection.insert_many(records)
    return len(records)


def load_to_mongo(summary: pd.DataFrame, settings: dict) -> int:
    """Connect to MongoDB Atlas with the given settings and load the summary into it."""
    from pymongo import MongoClient  # imported here so the CSV-only run doesn't need a database

    client = MongoClient(
        settings["url"],
        username=settings["user"],
        password=settings["password"],
        serverSelectionTimeoutMS=10000,  # fail after 10 s instead of 30 s
    )
    try:
        collection = client[settings["database"]][settings["collection"]]
        return load_to_collection(summary, collection)
    finally:
        client.close()


# ---------- Whole pipeline ----------


def run_pipeline(input_path: Path, output_path: Path, use_mongo: bool = True) -> dict:
    """Run extract -> clean -> add_mass_kg -> summarize -> load, and return run metrics.

    Also writes the rejected rows and the metrics next to the summary CSV.
    """
    start = time.perf_counter()
    output_path = Path(output_path)

    raw = extract(input_path)
    kept, rejected = clean(raw)
    summary = summarize(add_mass_kg(kept))

    load(summary, output_path)
    rejected.to_csv(output_path.parent / "rejected_rows.csv", index=False)

    settings = get_atlas_settings() if use_mongo else None
    mongo_written = load_to_mongo(summary, settings) if settings else None

    metrics = {
        "input_file": str(input_path),
        "output_file": str(output_path),
        "records_read": len(raw),
        "duplicates_removed": int((rejected["reason"] == "duplicate row").sum()),
        "records_rejected": len(rejected),
        "records_kept": len(kept),
        "summary_rows_written": len(summary),
        "mongo_documents_written": mongo_written,
        "elapsed_seconds": round(time.perf_counter() - start, 3),
    }
    with open(output_path.parent / "run_metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)
    return metrics


def main() -> None:
    """Command-line entry point, so the container runs the whole pipeline in one command."""
    parser = argparse.ArgumentParser(description="Palmer Penguins ETL pipeline")
    parser.add_argument("--input", type=Path, default=Path("data/penguins.csv"))
    parser.add_argument("--output", type=Path, default=Path("output/penguin_summary.csv"))
    parser.add_argument("--no-mongo", action="store_true", help="skip MongoDB even if MONGODB_ATLAS_URL is set")
    args = parser.parse_args()

    metrics = run_pipeline(args.input, args.output, use_mongo=not args.no_mongo)

    print("Pipeline finished")
    for name, value in metrics.items():
        print(f"  {name:<24} {value}")


if __name__ == "__main__":
    main()
