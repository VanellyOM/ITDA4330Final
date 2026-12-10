#validate.py
#Steps 2 and 4: data-quality checks.


import logging

import config

log = logging.getLogger(__name__)


class DataQualityError(Exception):
    """Raised when the data is too broken to load."""


def record(results, check, passed, failing=0, note=""):
    results.append({"check": check, "passed": passed, "failing_rows": int(failing), "note": note})
    level = logging.INFO if passed else logging.WARNING
    log.log(level, "CHECK %-35s %s (%d failing) %s", check, "PASS" if passed else "FAIL", failing, note)


def check_structure(readmissions, hospitals, results):
    """Stop the pipeline if either file has the wrong shape."""
    for name, df, required in [("readmissions", readmissions, config.READMISSION_COLUMNS),
                               ("hospitals", hospitals, config.HOSPITAL_COLUMNS)]:
        missing = [c for c in required if c not in df.columns]
        record(results, f"{name}_columns", not missing, len(missing),
               f"missing {missing}" if missing else "all required columns present")
        if missing:
            raise DataQualityError(f"{name} file is missing columns: {missing}")

    n = len(readmissions)
    ok = config.MIN_READMISSION_ROWS <= n <= config.MAX_READMISSION_ROWS
    record(results, "readmissions_row_count", ok, 0 if ok else 1, f"{n} rows")
    if not ok:
        raise DataQualityError(f"Readmissions has {n} rows; expected "
                               f"{config.MIN_READMISSION_ROWS}-{config.MAX_READMISSION_ROWS}")

    n = len(hospitals)
    ok = n >= config.MIN_HOSPITAL_ROWS
    record(results, "hospitals_row_count", ok, 0 if ok else 1, f"{n} rows")
    if not ok:
        raise DataQualityError(f"Hospitals has only {n} rows")


def check_rows(df, hospitals, results):
    """Return (good_rows, bad_rows). bad_rows has a 'reason' column."""
    err = df["excess_readmission_ratio"]
    rules = {
        "facility_id_is_6_chars": df["facility_id"].str.len() != 6,
        "measure_code_known": df["condition"].isna(),
        "dates_valid": df["start_date"].isna() | df["end_date"].isna(),
        "numbers_valid": df["bad_number"],
        "err_in_range": err.notna() & ((err < config.ERR_MIN) | (err > config.ERR_MAX)),
        "rates_in_range": (df["predicted_readmission_rate"] < config.RATE_MIN)
                          | (df["predicted_readmission_rate"] > config.RATE_MAX),
        "readmissions_not_above_discharges": df["number_of_readmissions"] > df["number_of_discharges"],
        "no_duplicate_rows": df.duplicated(subset=["facility_id", "measure_name", "start_date"]),
    }

    df = df.copy()
    df["reason"] = ""
    for check, failed in rules.items():
        failed = failed.fillna(False).astype(bool)
        record(results, check, failed.sum() == 0, failed.sum())
        df.loc[failed, "reason"] += check + ";"

    bad = df[df["reason"] != ""]
    good = df[df["reason"] == ""].drop(columns=["reason", "bad_number"])

    # Warning-only checks: logged, but rows are kept
    suppressed = good["excess_readmission_ratio"].isna().mean()
    record(results, "share_of_err_suppressed", True, 0, f"{suppressed:.1%} of ERR values are empty")

    both = good.dropna(subset=["excess_readmission_ratio", "expected_readmission_rate"])
    recalculated = both["predicted_readmission_rate"] / both["expected_readmission_rate"]
    off = ((recalculated - both["excess_readmission_ratio"]).abs() > 0.01).sum()
    record(results, "err_equals_predicted_div_expected", off == 0, off, f"{len(both)} rows checked")

    unknown = ~good["facility_id"].isin(hospitals["facility_id"])
    record(results, "hospital_found_in_general_info", True, 0,
           f"{good.loc[unknown, 'facility_id'].nunique()} hospitals not found; kept as placeholders")

    log.info("Row checks done: %d good rows, %d rejected", len(good), len(bad))
    return good, bad
