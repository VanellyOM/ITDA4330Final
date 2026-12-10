#config.py
#Settings for the HRRP pipeline. Change values here instead of inside the code.


from pathlib import Path

# ---------- Folders and files ----------
PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
OUTPUT_DIR = PROJECT_DIR / "output"
DB_PATH = OUTPUT_DIR / "hrrp.db"
LOG_FILE = OUTPUT_DIR / "pipeline.log"

# ---------- CMS Provider Data Catalog API ----------
BASE_URL = "https://data.cms.gov/provider-data/api/1"
PAGE_SIZE = 1500          # the most rows the CMS API returns per request
MAX_RETRIES = 3           # how many times to retry a failed request
TIMEOUT = 30              # seconds to wait for each request

# Dataset name -> CMS dataset ID
DATASETS = {
    "readmissions": "9n3s-kdb3",   # Hospital Readmissions Reduction Program
    "hospitals": "xubh-q36u",      # Hospital General Information
}

# ---------- Data-quality rules ----------
MIN_READMISSION_ROWS = 10000
MAX_READMISSION_ROWS = 50000
MIN_HOSPITAL_ROWS = 3000
ERR_MIN, ERR_MAX = 0.2, 3.0        # reasonable range for the excess readmission ratio
RATE_MIN, RATE_MAX = 0.0, 100.0    # readmission rates are percentages

# Text CMS uses instead of a number
MISSING_VALUES = ["N/A", "Not Available", "Too Few to Report", ""]

# HRRP measure codes -> readable condition names
MEASURES = {
    "READM-30-AMI-HRRP": "Heart Attack (AMI)",
    "READM-30-CABG-HRRP": "Bypass Surgery (CABG)",
    "READM-30-COPD-HRRP": "COPD",
    "READM-30-HF-HRRP": "Heart Failure",
    "READM-30-HIP-KNEE-HRRP": "Hip/Knee Replacement",
    "READM-30-PN-HRRP": "Pneumonia",
}

# Columns each file must have (names after cleaning the headers)
READMISSION_COLUMNS = [
    "facility_name", "facility_id", "state", "measure_name", "number_of_discharges",
    "footnote", "excess_readmission_ratio", "predicted_readmission_rate",
    "expected_readmission_rate", "number_of_readmissions", "start_date", "end_date",
]
HOSPITAL_COLUMNS = [
    "facility_id", "facility_name", "citytown", "state", "hospital_type",
    "hospital_ownership", "emergency_services", "hospital_overall_rating",
]
