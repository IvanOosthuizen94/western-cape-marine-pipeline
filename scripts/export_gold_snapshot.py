import os
from pathlib import Path
from databricks import sql
from dotenv import load_dotenv

load_dotenv()

HOST = "dbc-4cb9959c-3d04.cloud.databricks.com"
HTTP_PATH = "/sql/1.0/warehouses/7addac8f74eaa5c8"
TOKEN = os.getenv("DATABRICKS_TOKEN")

if not TOKEN:
    raise ValueError("DATABRICKS_TOKEN environment variable is missing.")

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def export_tables() -> None:
    print("Connecting to Databricks SQL Warehouse...")
    with sql.connect(
        server_hostname=HOST,
        http_path=HTTP_PATH,
        access_token=TOKEN,
    ) as conn:
        with conn.cursor() as cursor:
            print("Fetching dim_launch_spots...")
            cursor.execute("SELECT * FROM workspace.default.dim_launch_spots ORDER BY spot_name")
            spots_df = cursor.fetchall_arrow().to_pandas()
            spots_path = OUTPUT_DIR / "dim_launch_spots.parquet"
            spots_df.to_parquet(spots_path, index=False)
            print(f"Saved {len(spots_df)} rows to {spots_path}")

            print("Fetching fct_marine_forecasts...")
            cursor.execute(
                """
                SELECT *
                FROM workspace.default.fct_marine_forecasts
                ORDER BY spot_id, forecast_time_sast
                """
            )
            forecasts_df = cursor.fetchall_arrow().to_pandas()
            forecasts_path = OUTPUT_DIR / "fct_marine_forecasts.parquet"
            forecasts_df.to_parquet(forecasts_path, index=False)
            print(f"Saved {len(forecasts_df)} rows to {forecasts_path}")


if __name__ == "__main__":
    export_tables()