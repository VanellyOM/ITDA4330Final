#ITDA4330 - Final Exam
#Vanelly Mora 
#Extracts, validates, transforms, and loads HRRP data.

import argparse
import hashlib
import logging
import sys
from datetime import datetime

# Don't create __pycache__ folders
sys.dont_write_bytecode = True

import config
import extract
import load
import transform
import validate


def setup_logging():
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(module)-9s | %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(), logging.FileHandler(config.LOG_FILE)],
    )


def csv_fingerprint():
    """For CSV runs: a fingerprint of both files, so we can tell if they changed."""
    md5 = hashlib.md5()
    for name in config.DATASETS:
        md5.update((config.DATA_DIR / f"{name}.csv").read_bytes())
    return "files:" + md5.hexdigest()[:12]


def run(source="api", full_refresh=False):
    log = logging.getLogger("main")
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    conn = load.connect(config.DB_PATH)
    run_info = {"run_id": run_id, "source": source, "status": "FAILED"}
    log.info("===== Run %s started (source=%s) =====", run_id, source)

    try:
        # ---------- 1. EXTRACT ----------
        if source == "api":
            version = ";".join(extract.get_last_modified(n) for n in config.DATASETS)
        else:
            version = csv_fingerprint()
        run_info["data_version"] = version

        # Incremental check: stop early if the data is the same as the last successful load
        if not full_refresh and version == load.last_data_version(conn):
            log.info("Data has not changed since the last load (%s). Nothing to do.", version)
            run_info["status"] = "SKIPPED"
            return 0

        if source == "api":
            for name in config.DATASETS:
                extract.download_dataset(name)
        readmissions_raw = extract.read_dataset("readmissions")
        hospitals_raw = extract.read_dataset("hospitals")
        run_info["rows_read"] = len(readmissions_raw)

        # ---------- 2. VALIDATE STRUCTURE ----------
        results = []
        validate.check_structure(readmissions_raw, hospitals_raw, results)

        # ---------- 3. TRANSFORM ----------
        readmissions = transform.clean_readmissions(readmissions_raw)
        hospitals = transform.clean_hospitals(hospitals_raw)

        # ---------- 4. VALIDATE ROWS ----------
        good, rejected = validate.check_rows(readmissions, hospitals, results)
        run_info["rows_rejected"] = len(rejected)

        # ---------- 5. LOAD ----------
        counts = load.load_all(conn, hospitals, good, config.MEASURES)
        load.save_checks(conn, run_id, results, rejected)
        run_info.update(counts, status="SUCCESS")
        log.info("===== Run %s SUCCESS: %d read, %d rejected, %d inserted, %d updated, %d unchanged =====",
                 run_id, len(readmissions_raw), len(rejected), counts["inserted"],
                 counts["updated"], counts["unchanged"])
        return 0

    except validate.DataQualityError as error:
        log.error("Run stopped by a data-quality check: %s", error)
        run_info["message"] = str(error)
        return 1
    except Exception as error:
        log.exception("Run failed: %s", error)
        run_info["message"] = f"{type(error).__name__}: {error}"
        return 1
    finally:
        load.save_run(conn, run_info)
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HRRP readmissions ETL pipeline")
    parser.add_argument("--source", choices=["api", "csv"], default="api",
                        help="api = download from CMS (default), csv = use files in data/")
    parser.add_argument("--full-refresh", action="store_true",
                        help="load even if the data has not changed")
    args = parser.parse_args()

    setup_logging()
    sys.exit(run(args.source, args.full_refresh))
