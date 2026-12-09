"""Tests for the penguin ETL pipeline.

tests/sample_penguins.csv has 7 rows:
  - 3 Adelie/Torgersen penguins: 3750, 3800, 3250 g
  - 1 Adelie/Torgersen row with every measurement NA  -> rejected
  - 2 Gentoo/Biscoe penguins: 4500, 5700 g
  - 1 exact copy of the first Adelie row              -> dropped as a duplicate
So the expected summary is Adelie/Torgersen 3 penguins at 3.6 kg and
Gentoo/Biscoe 2 penguins at 5.1 kg (tests/expected_summary.csv).

Run with:  pytest -v
"""

from pathlib import Path

import pandas as pd
import pytest

from penguin_etl.pipeline import (
    EXPECTED_COLUMNS,
    SUMMARY_COLUMNS,
    add_mass_kg,
    clean,
    extract,
    load,
    load_to_collection,
    run_pipeline,
    summarize,
)

TESTS_DIR = Path(__file__).parent
SAMPLE = TESTS_DIR / "sample_penguins.csv"
EXPECTED_SUMMARY = TESTS_DIR / "expected_summary.csv"


def make_rows(rows):
    """Build a raw DataFrame from a list of (species, island, body_mass_g, sex) tuples."""
    return pd.DataFrame(
        [
            {
                "species": species,
                "island": island,
                "bill_length_mm": 40.0,
                "bill_depth_mm": 18.0,
                "flipper_length_mm": 190,
                "body_mass_g": mass,
                "sex": sex,
                "year": 2007,
            }
            for species, island, mass, sex in rows
        ]
    )


# ---------- 1. Extraction ----------


def test_extract_sample_gives_7_rows_and_expected_columns():
    """The sample file -> 7 records with exactly the 8 expected fields, and NA read as missing."""
    df = extract(SAMPLE)

    assert len(df) == 7
    assert list(df.columns) == EXPECTED_COLUMNS
    assert df.loc[0, "species"] == "Adelie"
    assert df.loc[0, "body_mass_g"] == 3750
    assert pd.isna(df.loc[3, "body_mass_g"])  # the all-NA row


def test_extract_missing_column_raises_clear_error(tmp_path):
    """A file without body_mass_g -> ValueError that names the missing column."""
    bad_file = tmp_path / "no_mass.csv"
    bad_file.write_text("species,island,bill_length_mm,bill_depth_mm,flipper_length_mm,sex,year\n"
                        "Adelie,Dream,39,18,190,male,2008\n")

    with pytest.raises(ValueError, match="body_mass_g"):
        extract(bad_file)


# ---------- 2. Transformation ----------


def test_add_mass_kg_converts_grams_to_kilograms():
    """3750 g -> 3.75 kg and 5700 g -> 5.7 kg."""
    df = add_mass_kg(make_rows([("Adelie", "Dream", 3750, "male"), ("Gentoo", "Biscoe", 5700, "male")]))

    assert df["body_mass_kg"].tolist() == [3.75, 5.7]


def test_summarize_counts_and_averages_by_species_and_island():
    """Adelie/Dream 3000 + 4000 g -> 2 penguins at 3.5 kg; Gentoo/Biscoe 5000 g -> 1 at 5.0 kg."""
    rows = make_rows([
        ("Adelie", "Dream", 3000, "male"),
        ("Adelie", "Dream", 4000, "female"),
        ("Gentoo", "Biscoe", 5000, "male"),
    ])
    summary = summarize(add_mass_kg(rows))

    assert summary.to_dict(orient="records") == [
        {"species": "Adelie", "island": "Dream", "penguins": 2, "avg_body_mass_kg": 3.5},
        {"species": "Gentoo", "island": "Biscoe", "penguins": 1, "avg_body_mass_kg": 5.0},
    ]


def test_clean_drops_duplicates_and_tidies_text():
    """Two identical rows -> one kept; ' Male ' -> 'male'; missing sex -> 'unknown'."""
    rows = make_rows([
        ("Adelie", "Dream", 3500, " Male "),
        ("Adelie", "Dream", 3500, " Male "),
        ("Gentoo", "Biscoe", 5000, None),
    ])
    kept, rejected = clean(rows)

    assert len(kept) == 2
    assert kept["sex"].tolist() == ["male", "unknown"]
    assert rejected["reason"].tolist() == ["duplicate row"]


# ---------- 3. Invalid or missing data ----------


def test_clean_rejects_missing_and_invalid_body_mass():
    """Body mass of NA, 'abc', or -10 -> all three rejected with a reason; the valid row is kept."""
    rows = make_rows([
        ("Adelie", "Dream", 3500, "male"),
        ("Adelie", "Dream", None, "male"),
        ("Adelie", "Dream", "abc", "female"),
        ("Adelie", "Dream", -10, "female"),
    ])
    kept, rejected = clean(rows)

    assert kept["body_mass_g"].tolist() == [3500]
    assert len(rejected) == 3
    assert set(rejected["reason"]) == {"missing or invalid body_mass_g"}


# ---------- 4. Loading ----------


def test_load_writes_csv_with_expected_fields_and_values(tmp_path):
    """A 1-row summary -> a CSV (in a new folder) that reads back with the same columns and values."""
    summary = pd.DataFrame([{"species": "Chinstrap", "island": "Dream", "penguins": 4, "avg_body_mass_kg": 3.73}])
    out = tmp_path / "new_folder" / "summary.csv"

    load(summary, out)
    saved = pd.read_csv(out)

    assert list(saved.columns) == SUMMARY_COLUMNS
    assert saved.to_dict(orient="records") == summary.to_dict(orient="records")


class FakeCollection:
    """Stands in for a MongoDB collection, so this test doesn't need a database."""

    def __init__(self):
        self.docs = [{"old": "document"}]

    def delete_many(self, query):
        self.docs = []

    def insert_many(self, records):
        self.docs.extend(records)


def test_load_to_collection_replaces_old_documents():
    """Loading 2 summary rows -> the collection holds exactly those 2 documents, the old one is gone."""
    summary = pd.read_csv(EXPECTED_SUMMARY)
    collection = FakeCollection()

    written = load_to_collection(summary, collection)

    assert written == 2
    assert collection.docs == summary.to_dict(orient="records")


# ---------- 5. Complete pipeline ----------


def test_full_pipeline_on_sample_matches_expected_output(tmp_path):
    """sample_penguins.csv -> output equal to expected_summary.csv, plus the right run metrics."""
    out = tmp_path / "penguin_summary.csv"

    metrics = run_pipeline(SAMPLE, out, use_mongo=False)

    pd.testing.assert_frame_equal(pd.read_csv(out), pd.read_csv(EXPECTED_SUMMARY))
    assert metrics["records_read"] == 7
    assert metrics["duplicates_removed"] == 1
    assert metrics["records_rejected"] == 2
    assert metrics["records_kept"] == 5
    assert metrics["summary_rows_written"] == 2
    assert (tmp_path / "rejected_rows.csv").exists()
    assert (tmp_path / "run_metrics.json").exists()
