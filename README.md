# Western Cape Marine Weather Pipeline & Kayak Launch Dashboard

[![Daily Western Cape Marine Ingestion](https://github.com/IvanOosthuizen94/western-cape-marine-pipeline/actions/workflows/daily_ingest.yml/badge.svg)](https://github.com/IvanOosthuizen94/western-cape-marine-pipeline/actions/workflows/daily_ingest.yml)
[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](<YOUR_STREAMLIT_URL>)

**Live Dashboard:** [<YOUR_STREAMLIT_URL>](<YOUR_STREAMLIT_URL>)

An end-to-end automated data engineering pipeline and interactive web application that ingests hourly marine and atmospheric forecasts across key Western Cape kayak launch sites (Melkbosstrand, Three Anchor Bay, Fish Hoek, Buffels Bay, and Gordon's Bay), transforms them through a Medallion architecture, validates data quality with `dbt`, and classifies safe launch windows in metric units (`km/h`, `m`, `s`, `°C`).

---

## Dashboard Preview

| Western Cape Map & Live Status Badges | KPI Summary, Launch Window & Swell Forecast |
| :---: | :---: |
| ![Western Cape Map](assets/map_overview.png) | ![KPIs and Swell Forecast](assets/spot_drilldown_1.png) |

| Hourly Wind Speed & Direction | Temperature Trends & Hourly Breakdown |
| :---: | :---: |
| ![Hourly Wind Forecast](assets/spot_drilldown_2.png) | ![Temperature and Hourly Table](assets/spot_drilldown_3.png) |

---

## Architecture & Data Flow

```mermaid
flowchart LR
    A[Open-Meteo Marine & Weather APIs] -->|Python Ingestion| B[(Azure ADLS Gen2<br/>Bronze JSON)]
    B -->|Databricks Job / PySpark| C[(Databricks Delta<br/>Silver Layer)]
    C -->|dbt Core Models & Tests| D[(Databricks Gold<br/>dim_launch_spots & fct_marine_forecasts)]
    D -->|Parquet Export Snapshot| E[(GitHub Repo<br/>data/*.parquet)]
    E -->|Auto-Deploy on Push| F[Streamlit Community Cloud<br/>Folium & Plotly App]
    D -.->|Optional Live Query| F
    G[GitHub Actions CRON<br/>Daily 05:00 SAST] -->|Orchestrates| A
    G -->|Triggers & Polls| C
    G -->|Runs & Tests| D
    G -->|Commits Snapshot| E
```

---

## Key Engineering Decisions

* **Medallion Architecture (Bronze → Silver → Gold):**
  * **Bronze (`ingestion/ingest_weather.py`):** Extracts raw hourly marine (`wave_height`, `swell_wave_height`, `swell_wave_period`, `sea_surface_temperature`) and atmospheric (`wind_speed_10m`, `wind_gusts_10m`, `wind_direction_10m`, `temperature_2m`) JSON payloads from Open-Meteo and lands partitioned daily files in Azure Data Lake Storage Gen2 (`bronze/YYYY-MM-DD/marine_weather.json`).
  * **Silver (Databricks PySpark):** Flattens nested hourly arrays, enforces schema types, standardizes SAST timestamps, and overwrites the managed Delta table `workspace.default.silver_marine_weather`.
  * **Gold (`dbt_marine/`):** Models a star-schema dimension (`dim_launch_spots`) and fact table (`fct_marine_forecasts`) with surrogate keys, metric unit conversions (`kn` → `km/h`), domain-specific launch classification (`GO - Ideal`, `CAUTION - Marginal`, `NO-GO - Unsafe`), and human-readable warning reasons (`High Wind Speeds`, `High Gusts Speed Warning`, `High Swell Warning`).
* **Automated Data Quality Gates (`dbt test`):** Enforces `not_null`, `unique`, `accepted_values`, and `relationships` tests across Gold models inside CI/CD before downstream snapshot exports occur.
* **Hybrid Snapshot Serving for Zero Cold-Start Latency:** Serverless/Free-tier SQL Warehouses auto-suspend when idle, introducing 30–60s cold-start delays on public web apps. After `dbt test` passes each morning at 05:00 SAST, GitHub Actions runs `scripts/export_gold_snapshot.py` to commit updated Parquet files (`data/*.parquet`), enabling sub-second page loads while preserving an optional live Databricks SQL query toggle in the UI.

---

## Tech Stack

* **Ingestion & Storage:** Python 3.11, `requests`, Azure Data Lake Storage Gen2 (`azure-storage-blob`)
* **Compute & Transformation:** Databricks (PySpark, Delta Lake, Unity Catalog), `dbt-databricks`
* **Orchestration & CI/CD:** GitHub Actions (scheduled CRON + Databricks Jobs REST API polling + automated Git commits)
* **Frontend & Visualization:** Streamlit, Folium (`streamlit-folium`), Plotly, Pandas, PyArrow

---

## Repository Structure

```text
western-cape-marine-pipeline/
├── .github/workflows/
│   └── daily_ingest.yml             # Automated daily ETL, dbt run/test, and Parquet export
├── ingestion/
│   └── ingest_weather.py            # Open-Meteo API extractor -> Azure ADLS Gen2 Bronze
├── dbt_marine/
│   ├── models/
│   │   ├── dim_launch_spots.sql     # Launch site coordinates and coastline regions
│   │   ├── fct_marine_forecasts.sql # Hourly forecasts, metric conversions, GO/CAUTION/NO-GO rules
│   │   ├── schema.yml               # dbt data quality tests and column documentation
│   │   └── sources.yml              # Databricks Silver source definition
│   ├── dbt_project.yml
│   └── profiles.yml
├── scripts/
│   └── export_gold_snapshot.py      # Exports Gold Delta tables to Parquet for fast dashboard serving
├── data/                            # Daily automated Gold Parquet snapshots
├── assets/                          # Dashboard screenshots
├── app.py                           # Streamlit + Folium + Plotly web application
└── requirements.txt
```

---

## Local Setup

1. **Clone the repository and create a virtual environment:**
   ```bash
   git clone [https://github.com/IvanOosthuizen94/western-cape-marine-pipeline.git](https://github.com/IvanOosthuizen94/western-cape-marine-pipeline.git)
   cd western-cape-marine-pipeline
   python -m venv .venv
   source .venv/Scripts/activate  # On macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. **Configure environment variables (`.env`):**
   ```env
   AZURE_STORAGE_CONNECTION_STRING="your_azure_connection_string"
   DATABRICKS_HOST="[https://your-workspace.cloud.databricks.com](https://your-workspace.cloud.databricks.com)"
   DATABRICKS_TOKEN="your_databricks_pat"
   DATABRICKS_JOB_ID="your_silver_job_id"
   ```
3. **Run the dashboard locally:**
   ```bash
   streamlit run app.py
   ```