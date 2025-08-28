
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from datetime import datetime
from pathlib import Path
import yaml, json
import pandas as pd
import pyodbc
import re
import time

# Load configs
ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config.yml").read_text())
with open("config.json", "r") as f:
    config = json.load(f)
GURL = config["GURL"]
HEADERS = config["HEADERS"]
DATA_FOLDER = Path(ROOT / CFG["data_folder"])
DATA_FOLDER.mkdir(parents=True, exist_ok=True)


def download_latest_qgdpe_excel():
    print(f"Fetching QGDPE page: {GURL}")
    resp = requests.get(GURL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # Locate the QGDPE table
    table = soup.find("table", {"id": "myTable"})
    if not table:
        raise ValueError("Could not find QGDPE table on page")

    # First row in tbody
    first_row = table.find("tbody").find("tr")
    cols = first_row.find_all("td")

    # File title (e.g. QGDPE_Expenditure Approach_June 2025_GSS)
    excel_title = cols[0].get_text(strip=True)

    # File link
    a_tag = first_row.find("a", href=True)
    excel_link = urljoin(GURL, a_tag["href"])

    if not excel_link:
        raise ValueError("No valid QGDPE Excel link found in first row.")

    # --- Check if already downloaded ---
    safe_title = excel_title.replace(" ", "_").replace("–", "-")
    existing_files = list(DATA_FOLDER.glob(f"{safe_title}*.xlsx"))
    if existing_files:
        print(f"Already downloaded: {excel_title}")
        return existing_files[0]

    # Download Excel
    resp_file = requests.get(excel_link, headers=HEADERS, timeout=60)
    resp_file.raise_for_status()

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    filename = DATA_FOLDER / f"{safe_title}_{timestamp}.xlsx"
    with open(filename, "wb") as f:
        f.write(resp_file.content)

    print(f"Downloaded: {excel_title}")
    print(f"Saved to: {filename}")
    return filename


def clean_quarter_string(q_str):
    if not isinstance(q_str, str):
        return None
   
    q_str = q_str.replace("*", "").strip()

    q_str = re.sub(r"(\d{4})(Q\d)", r"\1 \2", q_str)
    parts = q_str.split()
    if len(parts) != 2:
        return None
    year, q = parts
    if q not in ["Q1", "Q2", "Q3", "Q4"]:
        return None
    return f"{year} {q}"

# Mapping from quarter → last day of that quarter
q_map = {"Q1": "03-31", "Q2": "06-30", "Q3": "09-30", "Q4": "12-31"}

def quarter_to_date_safe(q_str):
    year, q = q_str.split()
    return pd.to_datetime(f"{year}-{q_map[q]}")
def clean_qgdpe(file_path: str, last_n: int = 3, include_update: bool = True):
    # Load the target sheet
    xl = pd.ExcelFile(file_path)
    df = pd.read_excel(
        file_path,
        sheet_name="QGDP-E_Growth_Rate",
        skiprows=3,
        engine="openpyxl"
    )
    df = df.rename(columns={
        df.columns[1]: "Quarter",
        df.columns[11]: "GDP"
    })
    # Clean quarter strings
    df["Quarter_cleaned"] = df["Quarter"].apply(clean_quarter_string)

    # Build cleaned dataframe
    cleaned = pd.DataFrame({
        "DATE": df["Quarter_cleaned"].dropna().apply(quarter_to_date_safe),
        "GDP": df["GDP"]
    })
    cleaned = cleaned.dropna()
    if include_update:
        cleaned = cleaned.tail(last_n + 1)
    else:
        cleaned = cleaned.tail(last_n)
    cleaned = cleaned.reset_index(drop=True)
    return cleaned



class GDPDatabaseWriter:
    def __init__(self, db_config, table_name="t_npl_raw_GDP"):
        self.db_config = db_config
        self.table_name = table_name
        self.last_run_date = None

    def get_db_connection(self):
        trust_value = self.db_config.get('trust_server_certificate', False)
        trust_str = "yes" if trust_value else "no"
        conn_str = (
            f"DRIVER={self.db_config['driver']};"
             f"SERVER={self.db_config['server']},1433;"
            f"DATABASE={self.db_config['database']};"
            f"UID={self.db_config['username']};"
            f"PWD={self.db_config['password']};"
            f"TrustServerCertificate={trust_str};"
            "Encrypt=no;"
            "Connection Timeout=30;"
        )
       
        return pyodbc.connect(conn_str)

    def get_last_db_date(self):
        """Return most recent DATE in GDP table"""
        query = f"SELECT MAX(DATE) FROM {self.table_name}"
        con = self.get_db_connection()
        try:
            cur = con.cursor()
            cur.execute(query)
            row = cur.fetchone()
            return row[0] if row and row[0] else None
        finally:
            con.close()

    def write_gdp_to_db(self, df):
        """
        Insert cleaned GDP DataFrame into SQL Server.
        df: pandas DataFrame with columns [DATE, GDP]
        """
        if df.empty:
            print("⚠️ No GDP data to insert.")
            return
        last_db_date = self.get_last_db_date()
        if last_db_date:
            last_db_date = pd.to_datetime(last_db_date)   # ✅ Convert to Timestamp
            df = df[df["DATE"] > last_db_date]

        if df.empty:
            print("✅ No new GDP rows (DB up-to-date).")
            return
        insert_sql = f"INSERT INTO {self.table_name} (DATE, GDP) VALUES (?, ?)"
        con = self.get_db_connection()
        try:
            cur = con.cursor()
            for _, row in df.iterrows():
                cur.execute(insert_sql, row["DATE"], float(row["GDP"]))
            con.commit()
            print(f"✅ Inserted {len(df)} new GDP rows into {self.table_name}.")
        finally:
            con.close()

    def run(self, clean_gdp_func, file_path):
        """Scheduler: every Monday at 17:00 → run once, then sleep for 7 days"""
        while True:
            now = datetime.now()
            print(f"[{now}] Scheduler waking up...")
            if (self.last_run_date != now.date() and 
                now.weekday() == 0 and now.hour >= 17):  
                print("⏰ Monday 17:00 → Running GDP extraction")
                file_path = download_latest_qgdpe_excel()
                df = clean_gdp_func(file_path)
                self.write_gdp_to_db(df)
                self.last_run_date = now.date()
                time.sleep(7 * 24 * 3600)  
            elif now.weekday() == 0 and now.hour < 17:
                print("⌛ Monday but before 17:00 → Sleeping 1 hour")
                time.sleep(3600)
            else:
                print("😴 Not Monday → Sleeping 1 day")
                time.sleep(86400)
