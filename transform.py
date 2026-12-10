#transform.py
#Step 3: clean and standardize the data.


import hashlib
import logging

import pandas as pd

import config

log = logging.getLogger(__name__)


def to_number(series):
    """Turn text into numbers. 'N/A' and 'Too Few to Report' become empty (NaN)."""
    series = series.replace(config.MISSING_VALUES, pd.NA)
    return pd.to_numeric(series, errors="coerce")


def make_row_hash(row):
    """Short fingerprint of a row, used to see if a row changed since the last load."""
    text = "|".join(str(value) for value in row)
    return hashlib.md5(text.encode()).hexdigest()


def clean_readmissions(df):
    df = df.copy()

    # Trim spaces from every text column
    for col in df.columns:
        df[col] = df[col].str.strip()

    # Facility IDs must be 6 characters; Excel often drops the leading zero
    df["facility_id"] = df["facility_id"].str.zfill(6)
    df["state"] = df["state"].str.upper()

    # Remember which values CMS hid (suppressed) BEFORE turning them into empty values
    df["readmissions_suppressed"] = df["number_of_readmissions"].isin(config.MISSING_VALUES).astype(int)

    # Text -> numbers. Keep track of values that are not numbers and not a known placeholder.
    df["bad_number"] = False
    for col in ["number_of_discharges", "number_of_readmissions", "excess_readmission_ratio",
                "predicted_readmission_rate", "expected_readmission_rate"]:
        original = df[col]
        df[col] = to_number(original)
        df["bad_number"] |= df[col].isna() & ~original.isin(config.MISSING_VALUES)

    # Dates: MM/DD/YYYY -> YYYY-MM-DD
    df["start_date"] = pd.to_datetime(df["start_date"], format="%m/%d/%Y", errors="coerce").dt.strftime("%Y-%m-%d")
    df["end_date"] = pd.to_datetime(df["end_date"], format="%m/%d/%Y", errors="coerce").dt.strftime("%Y-%m-%d")

    # Add readable condition names
    df["condition"] = df["measure_name"].map(config.MEASURES)

    # Label each result: ERR above 1.0 means more readmissions than expected
    df["result"] = "Not reported"
    df.loc[df["excess_readmission_ratio"] > 1, "result"] = "Worse than expected"
    df.loc[df["excess_readmission_ratio"] <= 1, "result"] = "As or better than expected"

    before = len(df)
    df = df.drop_duplicates()
    if len(df) < before:
        log.warning("Removed %d duplicate rows", before - len(df))

    value_columns = ["number_of_discharges", "number_of_readmissions", "excess_readmission_ratio",
                     "predicted_readmission_rate", "expected_readmission_rate", "footnote"]
    df["row_hash"] = df[value_columns].apply(make_row_hash, axis=1)
    log.info("Cleaned %d readmission rows", len(df))
    return df


def ownership_group(value):
    """Group CMS's 12 ownership labels into 4 simple groups."""
    value = str(value).lower()
    if "non-profit" in value:
        return "Non-profit"
    if value.startswith("proprietary"):
        return "For-profit"
    if value.startswith("physician"):
        return "Physician-owned"
    if value.startswith("government") or "veterans" in value or "defense" in value:
        return "Government"
    return "Other"


def clean_hospitals(df):
    df = df[config.HOSPITAL_COLUMNS].copy()
    for col in df.columns:
        df[col] = df[col].str.strip()

    df["facility_id"] = df["facility_id"].str.zfill(6)
    df["state"] = df["state"].str.upper()
    df["ownership"] = df["hospital_ownership"].apply(ownership_group)
    df["star_rating"] = to_number(df["hospital_overall_rating"])
    df["emergency_services"] = (df["emergency_services"].str.lower() == "yes").astype(int)
    df = df.rename(columns={"citytown": "city"})
    df = df.drop_duplicates(subset="facility_id")

    df["row_hash"] = df.apply(make_row_hash, axis=1)
    log.info("Cleaned %d hospitals", len(df))
    return df
