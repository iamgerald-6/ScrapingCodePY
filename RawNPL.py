import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from datetime import datetime
from pathlib import Path
import yaml, json
import pdfplumber
import pandas as pd
from datetime import datetime
import pyodbc
import re
import time
ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config.yml").read_text())
with open("config.json", "r") as f:
    config = json.load(f)
SURL = config["SURL"]
HEADERS = config["HEADERS"]
DATA_FOLDER = Path(ROOT / CFG["data_folder"])
DATA_FOLDER.mkdir(parents=True, exist_ok=True)

def download_latest_summary_pdf():
    print(f"Fetching summary page: {SURL}")
    resp = requests.get(SURL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    # Find target PDF link
    pdf_link = None
    pdf_title = None
    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True)
        if "Summary of Economic and Financial Data" in text and "Charts" not in text:
            pdf_link = urljoin(SURL, a["href"])
            pdf_title = text
            break
    if not pdf_link:
        raise ValueError("No valid 'Summary of Economic and Financial Data' PDF link found.")
    #checks if we already have this file ---
    safe_title = pdf_title.replace(" ", "_").replace("–", "-")
    existing_files = list(DATA_FOLDER.glob(f"{safe_title}*.pdf"))
    if existing_files:
        print(f"Already downloaded: {pdf_title}")
        return existing_files[0]   
    resp_file = requests.get(pdf_link, headers=HEADERS, timeout=60)
    resp_file.raise_for_status()
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    filename = DATA_FOLDER / f"{safe_title}_{timestamp}.pdf"
    with open(filename, "wb") as f:
        f.write(resp_file.content)
    print(f"Downloaded: {pdf_title}")
    print(f"Saved to: {filename}")
    return filename



def extract_npl_and_mpr_from_pdf(pdf_path: Path):
    results = {}
    with pdfplumber.open(pdf_path) as pdf:
        # --- MPR (page 5) ---
        page = pdf.pages[4]
        text = page.extract_text().splitlines()
        mpr_line = None
        for line in text:
                if "Monetary Policy Rate" in line:
                    mpr_line = line
                    break
        if mpr_line:
                print("\n🔎 Raw MPR Line Found:")
                print(mpr_line)
                tokens = mpr_line.replace("Monetary Policy Rate", "").split()
                values = [t for t in tokens if t.replace(".", "", 1).isdigit()]
                months = pd.date_range("2024-07-01", periods=len(values), freq="ME").strftime("%Y:%m")
                mpr_df = pd.DataFrame({"Date": months, "MPR": values})
                results["MPR"] = mpr_df
                print("\n✅ MPR Extracted:")
                print(mpr_df.head(12))

        # --- NPL (page 13) ---
        page = pdf.pages[12]
        text = page.extract_text().splitlines()
        npl_line = None
        for line in text:
            if "Non-Performing Loans" in line:
                npl_line = line
                break
        if npl_line:
  
            tokens = npl_line.replace("Non-Performing Loans", "").split()
            values = [t for t in tokens if t.replace(".", "", 1).isdigit()]
            print("Parsed NPL Numbers:", values)
            months = pd.date_range("2024-06-01", periods=len(values), freq="ME").strftime("%Y:%m")
            npl_df = pd.DataFrame({"Date": months, "NPL": values})

            results["NPL"] = npl_df
            print("\n✅ NPL Extracted:")
            print(npl_df.head(12))

         # --- Inflation (page 3) ---
        page = pdf.pages[2]
        text = page.extract_text().splitlines()
        inflation_line = None

        for i, line in enumerate(text):
            if "Year-on-Year" in line:
               
                for j in range(i+1, len(text)):
                    if "All Consumer Prices" in text[j]:
                        inflation_line = text[j]
                        break
                break
            
        if inflation_line:
         tokens = inflation_line.replace("All Consumer Prices", "").split()
         values = [t.strip("%") for t in tokens if t.replace(".", "", 1).isdigit()]

         start_month = pd.to_datetime("2024-06-01")
         months = pd.date_range(start=start_month, periods=len(values), freq="ME")
         inflation_df = pd.DataFrame({"Date": months, "Inflation": values})
         results["Inflation"] = inflation_df
         print("\n✅ Inflation Extracted:")
         print(inflation_df.head(12))

       # --- CBLR (page 5) ---
        page = pdf.pages[4]
        text = page.extract_text().splitlines()
        lending_line = None

        for i, line in enumerate(text):
            if "Credit Market" in line:
                print(line, "lineeee lending")
                for j in range(i+1, len(text)):
                    if "Average Lending Rate" in text[j]:
                        lending_line = text[j] 
                        break           
                break
        if lending_line:
            tokens = lending_line.replace("Average Lending Rate", "").split()
            values = [t.strip("%") for t in tokens if t.replace(".", "", 1).isdigit()]

            start_month = pd.to_datetime("2024-06-01")  # adjust first month
            months = pd.date_range(start=start_month, periods=len(values), freq="ME")

            lending_df = pd.DataFrame({"Date": months, "LendingRate": values})
            results["LendingRate"] = lending_df
            print("\n✅ Lending Rate Extracted:")
            print(lending_df.head(12))

        # --- GLA page 13 ---
        page = pdf.pages[12]  
        text = page.extract_text().splitlines()
        gla_line = None

        for i, line in enumerate(text):
            if "Total Advances" in line:
                for j in range(i+1, len(text)):
                    if "Annual Growth (%)" in text[j]:
                        gla_line = text[j]
                        break
                break
        if gla_line:
            print("\n🔎 Raw GLA Growth Line Found:")
            print(gla_line)
            tokens = gla_line.replace("Annual Growth (%)", "").split()
            values = [t.strip("%") for t in tokens if t.replace(".", "", 1).isdigit()]
            start_month = pd.to_datetime("2024-06-01")  
            months = pd.date_range(start=start_month, periods=len(values), freq="ME")
            gla_df = pd.DataFrame({"Date": months, "GLA": values})
            results["GLA"] = gla_df
            print("\n✅ GLA Growth Extracted:")
            print(gla_df.head(12))
    return results

def clean_npl(npl_df: pd.DataFrame):
    npl_df["DATE"] = pd.to_datetime(npl_df["Date"], format="%Y:%m", errors="coerce") + pd.offsets.MonthEnd(0)
    npl_df["NPL_diff"] = pd.to_numeric(npl_df["NPL"], errors="coerce")
    cleaned = npl_df[["DATE", "NPL_diff"]].dropna().reset_index(drop=True)
    print("\n Cleaned NPL (raw values kept as NPL_diff):")
    print(cleaned.head(10))  
    return cleaned

def clean_mpr(mpr_df: pd.DataFrame):
    """
    Clean raw MPR table extracted from PDF.
    Output columns: Year, Month, DATE, MPR
    """
    dates = pd.to_datetime(mpr_df["Date"], format="%Y:%m", errors="coerce") + pd.offsets.MonthEnd(0)
    cleaned = pd.DataFrame({
        "Year": dates.dt.year,
        "Month": dates.dt.month,
        "DATE": dates,
        "MPR": pd.to_numeric(mpr_df["MPR"], errors="coerce")
    })
    print("\n✅ Cleaned MPR (all rows):")
    print(cleaned.head(20))  
    return cleaned

def clean_inflation(inflation_df: pd.DataFrame):
    dates = pd.to_datetime(inflation_df["Date"], format="%Y:%m", errors="coerce") + pd.offsets.MonthEnd(0)
    cleaned = pd.DataFrame({
        "Year": dates.dt.year,
        "Month": dates.dt.month,
        "DATE": dates,
        "Headline Inflation (%)": pd.to_numeric(inflation_df["Inflation"], errors="coerce")
    })
    print("\n✅ Cleaned Inflation (all rows):")
    print(cleaned.head(20))
    return cleaned

def clean_lending(lending_df: pd.DataFrame):
    lending_df["DATE"] = pd.to_datetime(lending_df["Date"], errors="coerce") + pd.offsets.MonthEnd(0)
    lending_df["CBLR_diff"] = pd.to_numeric(lending_df["LendingRate"], errors="coerce")
    cleaned = lending_df[["DATE", "CBLR_diff"]].dropna().reset_index(drop=True)
    print("\n✅ Cleaned Lending Rate (CBLR_diff):")
    print(cleaned.head(12))
    return cleaned

def clean_gla(gla_df: pd.DataFrame):
    gla_df["DATE"] = pd.to_datetime(gla_df["Date"], errors="coerce") + pd.offsets.MonthEnd(0)
    gla_df["GLA_diff"] = pd.to_numeric(gla_df["GLA"], errors="coerce")
    cleaned = gla_df[["DATE", "GLA_diff"]].dropna().reset_index(drop=True)
    print("\n✅ Cleaned GLA Growth (GLA_diff):")
    print(cleaned.head(12))
    return cleaned

class DatabaseWriter:
    def __init__(self, db_config, table_name, columns):
        """
        db_config : dict with driver/server/db/user/pass
        table_name : str (e.g., 't_npl_raw_NPL')
        columns : list of str (column names in DB in insert order)
        """
        self.db_config = db_config
        self.table_name = table_name
        self.columns = columns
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
            f"Encrypt=no;"
            f"TrustServerCertificate={trust_str};"
            f"Connection Timeout=30;"
        )
        return pyodbc.connect(conn_str)

    def get_last_date(self):
        """Get the most recent DATE in this table."""
        query = f"SELECT MAX(DATE) FROM {self.table_name}"
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            row = cursor.fetchone()
            return row[0] if row and row[0] else None

    def insert(self, df: pd.DataFrame):
        """Insert only new rows into the configured table."""
        last_db_date = self.get_last_date()
        print(f"📌 Last DATE in {self.table_name}: {last_db_date}")
        # Ensure DATE is datetime
        df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce")
        # Filter newer rows only
        if last_db_date:
            last_db_date = pd.to_datetime(last_db_date)
            df = df[df["DATE"] > last_db_date]
        if df.empty:
            print(f"✅ No new rows to insert into {self.table_name}.")
            return
        # Insert rows
        placeholders = ", ".join(["?"] * len(self.columns))
        insert_sql = f"""
            INSERT INTO {self.table_name} ({", ".join(self.columns)})
            VALUES ({placeholders})
        """
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            for _, row in df.iterrows():
                cursor.execute(insert_sql, *(row[col] for col in self.columns))
            conn.commit()
        print(f"✅ Inserted {len(df)} new rows into {self.table_name}.")
    
    def run(self):
        """Scheduler: every Monday at 16:00 → run once, then sleep for 7 days"""
        while True:
            now = datetime.now()
            print(f"[{now}] Summary Scheduler waking up...")

            # Monday = 0, run if it's after 16:00 and not already run today
            if (self.last_run_date != now.date() and 
                now.weekday() == 0 and now.hour >= 17):

                print("⏰ Monday 16:00 → Running Summary PDF extraction")

                # Step 1: download latest Summary PDF
                pdf_path = download_latest_summary_pdf()

                # Step 2: extract from PDF
                extracted = extract_npl_and_mpr_from_pdf(pdf_path)

                db_config = CFG["database"]

                # Step 3: clean + insert
                if "NPL" in extracted:
                    cleaned_npl = clean_npl(extracted["NPL"])
                    DatabaseWriter(db_config, "t_npl_raw_NPL", ["DATE", "NPL_diff"]).insert(cleaned_npl)

                if "MPR" in extracted:
                    cleaned_mpr = clean_mpr(extracted["MPR"])
                    DatabaseWriter(db_config, "t_macro_econs_MPR", ["Year","Month","DATE","MPR"]).insert(cleaned_mpr)

                if "Inflation" in extracted:
                    cleaned_infl = clean_inflation(extracted["Inflation"])
                    DatabaseWriter(db_config, "t_macro_econs_Inflation", ["Year","Month","DATE","Headline Inflation (%)"]).insert(cleaned_infl)

                if "LendingRate" in extracted:
                    cleaned_lending = clean_lending(extracted["LendingRate"])
                    DatabaseWriter(db_config, "t_npl_raw_CBLR", ["DATE","CBLR_diff"]).insert(cleaned_lending)

                if "GLA" in extracted:
                    cleaned_gla = clean_gla(extracted["GLA"])
                    DatabaseWriter(db_config, "t_npl_raw_GLA", ["DATE","GLA_diff"]).insert(cleaned_gla)

                self.last_run_date = now.date()
                time.sleep(7 * 24 * 3600)  

            elif now.weekday() == 0 and now.hour < 17:
                print("⌛ Monday but before 16:00 → Sleeping 1 hour")
                time.sleep(3600)
            else:
                print("😴 Not Monday → Sleeping 1 day")
                time.sleep(86400)


