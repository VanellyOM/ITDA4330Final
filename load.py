#load.py
#Step 5: load the clean data into a SQLite database using a star schema.


import logging
import sqlite3
from datetime import datetime

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS dim_hospital (
    hospital_key        INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id         TEXT UNIQUE NOT NULL,
    facility_name       TEXT,
    city                TEXT,
    state               TEXT,
    hospital_type       TEXT,
    ownership           TEXT,
    star_rating         INTEGER,
    emergency_services  INTEGER,
    is_placeholder      INTEGER DEFAULT 0,   -- 1 = hospital missing from General Information
    row_hash            TEXT
);

CREATE TABLE IF NOT EXISTS dim_measure (
    measure_key   INTEGER PRIMARY KEY AUTOINCREMENT,
    measure_code  TEXT UNIQUE NOT NULL,
    condition     TEXT
);

CREATE TABLE IF NOT EXISTS dim_period (
    period_key  INTEGER PRIMARY KEY AUTOINCREMENT,
    start_date  TEXT,
    end_date    TEXT,
    UNIQUE (start_date, end_date)
);

CREATE TABLE IF NOT EXISTS fact_readmission (
    hospital_key                INTEGER REFERENCES dim_hospital(hospital_key),
    measure_key                 INTEGER REFERENCES dim_measure(measure_key),
    period_key                  INTEGER REFERENCES dim_period(period_key),
    number_of_discharges        INTEGER,
    number_of_readmissions      INTEGER,
    excess_readmission_ratio    REAL,
    predicted_readmission_rate  REAL,
    expected_readmission_rate   REAL,
    result                      TEXT,
    readmissions_suppressed     INTEGER,
    footnote                    TEXT,
    row_hash                    TEXT,
    loaded_at                   TEXT,
    PRIMARY KEY (hospital_key, measure_key, period_key)
);

CREATE TABLE IF NOT EXISTS etl_runs (
    run_id         TEXT PRIMARY KEY,
    source         TEXT,
    data_version   TEXT,    -- CMS "last modified" date or file fingerprint
    status         TEXT,    -- SUCCESS / SKIPPED / FAILED
    rows_read      INTEGER,
    rows_rejected  INTEGER,
    inserted       INTEGER,
    updated        INTEGER,
    unchanged      INTEGER,
    message        TEXT
);

CREATE TABLE IF NOT EXISTS dq_results (
    run_id TEXT, check_name TEXT, passed INTEGER, failing_rows INTEGER, note TEXT
);

CREATE TABLE IF NOT EXISTS rejected_rows (
    run_id TEXT, reason TEXT, facility_id TEXT, measure_name TEXT
);

-- Easy view for analysis: the fact table joined to all dimensions
CREATE VIEW IF NOT EXISTS readmissions_view AS
SELECT h.facility_id, h.facility_name, h.state, h.ownership, h.star_rating,
       m.condition, p.start_date, p.end_date,
       f.number_of_discharges, f.number_of_readmissions, f.excess_readmission_ratio,
       f.predicted_readmission_rate, f.expected_readmission_rate, f.result
FROM fact_readmission f
JOIN dim_hospital h ON h.hospital_key = f.hospital_key
JOIN dim_measure  m ON m.measure_key  = f.measure_key
JOIN dim_period   p ON p.period_key   = f.period_key;
"""


def clean_value(value):
    """pandas uses NaN/NA for empty values; SQLite needs None."""
    if value is None or value != value or str(value) in ("<NA>", "nan"):
        return None
    if hasattr(value, "item"):      # numpy number -> normal Python number
        return value.item()
    return value


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    return conn


def last_data_version(conn):
    row = conn.execute("SELECT data_version FROM etl_runs WHERE status = 'SUCCESS' "
                       "ORDER BY run_id DESC LIMIT 1").fetchone()
    return row[0] if row else None


def save_run(conn, run):
    conn.execute("INSERT OR REPLACE INTO etl_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                 [run.get(k) for k in ["run_id", "source", "data_version", "status", "rows_read",
                                       "rows_rejected", "inserted", "updated", "unchanged",
                                       "message"]])
    conn.commit()


def save_checks(conn, run_id, results, rejected):
    conn.executemany("INSERT INTO dq_results VALUES (?,?,?,?,?)",
                     [(run_id, r["check"], int(r["passed"]), r["failing_rows"], r["note"])
                      for r in results])
    conn.executemany("INSERT INTO rejected_rows VALUES (?,?,?,?)",
                     [(run_id, r.reason, r.facility_id, r.measure_name)
                      for r in rejected.itertuples()])
    conn.commit()


def load_all(conn, hospitals, readmissions, measures):
    """Load dimensions and facts in ONE transaction. If anything fails, nothing is saved."""
    now = datetime.now().isoformat(timespec="seconds")
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    try:
        cur = conn.cursor()

        # --- dim_hospital: insert new hospitals, update ones that changed ---
        for h in hospitals.itertuples():
            cur.execute("""
                INSERT INTO dim_hospital (facility_id, facility_name, city, state, hospital_type,
                                          ownership, star_rating, emergency_services, row_hash)
                VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(facility_id) DO UPDATE SET
                    facility_name=excluded.facility_name, city=excluded.city,
                    state=excluded.state, hospital_type=excluded.hospital_type,
                    ownership=excluded.ownership, star_rating=excluded.star_rating,
                    emergency_services=excluded.emergency_services,
                    row_hash=excluded.row_hash, is_placeholder=0
                WHERE dim_hospital.row_hash != excluded.row_hash OR dim_hospital.is_placeholder = 1
            """, [clean_value(v) for v in (h.facility_id, h.facility_name, h.city, h.state,
                                           h.hospital_type, h.ownership, h.star_rating,
                                           h.emergency_services, h.row_hash)])

        # Hospitals in the HRRP file but not in General Information: add a placeholder
        # so their readmission rows are not lost.
        missing = readmissions.drop_duplicates("facility_id")
        missing = missing[~missing["facility_id"].isin(hospitals["facility_id"])]
        for r in missing.itertuples():
            cur.execute("INSERT OR IGNORE INTO dim_hospital (facility_id, facility_name, state, "
                        "is_placeholder) VALUES (?,?,?,1)", (r.facility_id, r.facility_name, r.state))
        if len(missing):
            log.warning("Added %d placeholder hospitals", len(missing))

        # --- dim_measure and dim_period ---
        cur.executemany("INSERT OR IGNORE INTO dim_measure (measure_code, condition) VALUES (?,?)",
                        list(measures.items()))
        periods = readmissions[["start_date", "end_date"]].drop_duplicates()
        cur.executemany("INSERT OR IGNORE INTO dim_period (start_date, end_date) VALUES (?,?)",
                        periods.values.tolist())

        # --- look up the surrogate keys ---
        hospital_keys = dict(cur.execute("SELECT facility_id, hospital_key FROM dim_hospital"))
        measure_keys = dict(cur.execute("SELECT measure_code, measure_key FROM dim_measure"))
        period_keys = {(s, e): k for k, s, e in cur.execute("SELECT period_key, start_date, end_date FROM dim_period")}
        existing = {(h, m, p): row_hash for h, m, p, row_hash in cur.execute(
            "SELECT hospital_key, measure_key, period_key, row_hash FROM fact_readmission")}

        # --- fact_readmission: insert / update / skip ---
        for r in readmissions.itertuples():
            key = (hospital_keys[r.facility_id], measure_keys[r.measure_name],
                   period_keys[(r.start_date, r.end_date)])
            old_hash = existing.get(key)
            if old_hash == r.row_hash:
                counts["unchanged"] += 1
                continue
            counts["inserted" if old_hash is None else "updated"] += 1
            cur.execute("""
                INSERT INTO fact_readmission VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(hospital_key, measure_key, period_key) DO UPDATE SET
                    number_of_discharges=excluded.number_of_discharges,
                    number_of_readmissions=excluded.number_of_readmissions,
                    excess_readmission_ratio=excluded.excess_readmission_ratio,
                    predicted_readmission_rate=excluded.predicted_readmission_rate,
                    expected_readmission_rate=excluded.expected_readmission_rate,
                    result=excluded.result, readmissions_suppressed=excluded.readmissions_suppressed,
                    footnote=excluded.footnote, row_hash=excluded.row_hash, loaded_at=excluded.loaded_at
            """, key + tuple(clean_value(v) for v in (
                r.number_of_discharges, r.number_of_readmissions, r.excess_readmission_ratio,
                r.predicted_readmission_rate, r.expected_readmission_rate, r.result,
                r.readmissions_suppressed, r.footnote or None, r.row_hash, now)))

        conn.commit()
    except Exception:
        conn.rollback()
        log.error("Load failed - all changes were rolled back")
        raise

    log.info("Facts: %d inserted, %d updated, %d unchanged",
             counts["inserted"], counts["updated"], counts["unchanged"])
    return counts
