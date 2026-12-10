#extract.py
#Step 1: get the data.


import logging
import re
import time

import pandas as pd
import requests

import config

log = logging.getLogger(__name__)


def clean_column_name(name):
    """Make CSV headers match the API names. Example: 'City/Town' -> 'citytown'."""
    name = name.strip().lower().replace("/", "")
    name = re.sub(r"[^a-z0-9]+", "_", name)
    return name.strip("_")


def get_json(url, params=None):
    """Send a GET request and return the JSON. Retries if the request fails."""
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            response = requests.get(url, params=params, timeout=config.TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            log.warning("Request failed (attempt %d of %d): %s", attempt, config.MAX_RETRIES, error)
            if attempt == config.MAX_RETRIES:
                raise
            time.sleep(2 ** attempt)   # wait 2, 4, 8... seconds before trying again


def get_last_modified(name):
    """Ask CMS when the dataset was last updated (used for incremental loading)."""
    dataset_id = config.DATASETS[name]
    info = get_json(f"{config.BASE_URL}/metastore/schemas/dataset/items/{dataset_id}")
    return info.get("modified", "unknown")


def download_dataset(name):
    """Download every row of a dataset from the CMS API and save it as a CSV."""
    dataset_id = config.DATASETS[name]
    url = f"{config.BASE_URL}/datastore/query/{dataset_id}/0"
    all_rows = []
    offset = 0
    total = None

    while True:
        params = {"limit": config.PAGE_SIZE, "offset": offset, "count": "true", "results": "true"}
        page = get_json(url, params)
        rows = page.get("results", [])
        total = page.get("count", total)
        all_rows.extend(rows)
        log.info("%s: downloaded %d of %s rows", name, len(all_rows), total)

        if len(rows) < config.PAGE_SIZE:   # last page
            break
        offset += config.PAGE_SIZE

    if total is not None and len(all_rows) != int(total):
        raise ValueError(f"{name}: expected {total} rows but received {len(all_rows)}")

    df = pd.DataFrame(all_rows)
    config.DATA_DIR.mkdir(exist_ok=True)
    df.to_csv(config.DATA_DIR / f"{name}.csv", index=False)
    log.info("%s: saved %d rows to data/%s.csv", name, len(df), name)
    return df


def read_dataset(name):
    """Read a dataset from data/<name>.csv. Everything is read as text on purpose,
    so IDs like '010001' keep their leading zeros."""
    path = config.DATA_DIR / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run with --source api to download it.")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [clean_column_name(c) for c in df.columns]
    log.info("%s: read %d rows from %s", name, len(df), path.name)
    return df
