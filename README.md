# HRRP Readmissions Data Pipeline

## Project Overview

This Data Engineering Capstone project uses CMS hospital readmission and hospital general information data to analyze hospital performance. The ETL pipeline extracts, cleans, validates, and loads data into a SQLite database for healthcare analytics.

## Tools and Technologies

Python, SQL, SQLite, Pandas, Requests, and Matplotlib.

## Data Sources

| Dataset | CMS ID | Records |
|---|---|---:|
| Hospital Readmissions Reduction Program (HRRP) | 9n3s-kdb3 | 18,330 |
| Hospital General Information | xubh-q36u | 5,435 |

Source: [CMS Provider Data Catalog](https://data.cms.gov/provider-data/)

## ETL Process

- **Extract:** Retrieve data from the CMS API or local CSV files.
- **Transform:** Clean and standardize the data.
- **Validate:** Check data quality before and after transformation.
- **Load:** Store validated data in a SQLite database.
- **Update:** Process new or changed data without creating duplicates.

## Repository Structure

| File/Folder | Description |
|---|---|
| `main.py` | Runs the ETL pipeline |
| `config.py` | Pipeline configuration |
| `extract.py` | Retrieves source data |
| `transform.py` | Cleans and standardizes data |
| `validate.py` | Performs data-quality checks |
| `load.py` | Creates and loads the database |
| `analysis.py` | Analyzes data and generates charts |
| `data/` | Source files and database |
| `output/` | Logs, charts, and results |
| `requirements.txt` | Required Python packages |

## How to Run

```bash
pip install -r requirements.txt
python main.py
python analysis.py
```

Additional options:

```bash
python main.py --source csv
python main.py --full-refresh
```

## Database Design

The database uses a star schema with one fact table and three dimension tables:

- `fact_readmission` — Readmission records
- `dim_hospital` — Hospital information
- `dim_measure` — Medical conditions
- `dim_period` — Reporting periods

Additional tables track pipeline runs, validation results, and rejected records.

## Data Quality

The pipeline performs 15 data-quality checks, including missing values, duplicates, valid dates, facility IDs, and numerical ranges. Invalid records are rejected, and warnings are logged.

## Results

- 18,330 records successfully loaded.
- Zero rejected records.
- 36.1% of readmission ratios suppressed by CMS.
- 37 unmatched hospitals retained as placeholders.
- 1-star hospitals performed worse than expected 72.5% of the time, compared to 30.7% for 5-star hospitals.

## Limitations and Future Improvements

The dataset covers July 2021 through June 2024. Future improvements include adding historical data and automating pipeline updates.