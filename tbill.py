# import requests
# import yaml
# from bs4 import BeautifulSoup
# from datetime import datetime
# import pyodbc
# import time
# from pathlib import Path
# import json

# # Resolve paths relative to tbill.py's folder
# ROOT = Path(__file__).resolve().parent

# # Load configuration from config.yml / config.yaml (next to tbill.py)
# def load_yaml_config():
#     for name in ("config.yml", "config.yaml"):
#         p = ROOT / name
#         if p.exists():
#             with p.open("r") as f:
#                 return yaml.safe_load(f)
#     raise FileNotFoundError(
#         f"Couldn't find config.yml or config.yaml next to tbill.py. Looked in: {ROOT}"
#     )

# CFG = load_yaml_config()
# print("Loaded DB config:", CFG["database"])

# # data_folder is optional; default to "data"
# INT = (ROOT / CFG.get("data_folder", "data") / "interim")
# INT.mkdir(parents=True, exist_ok=True)
# print(pyodbc.drivers(),": testtting")

# class TreasuryBillRates:
#     last_run_date = None

#     def __init__(self):
#         # Load JSON config from the same folder
#         with (ROOT / "config.json").open("r") as f:
#             config = json.load(f)

#         # Validate or set defaults
#         self.url = config.get("URL")
#         if not self.url:
#             raise KeyError("Missing 'URL' in config.json")

#         self.headers = config.get("HEADERS", {"User-Agent": "Mozilla/5.0"})
#         self.filename = config.get("FILENAME", "treasury_bills.csv")

#         self.db_config = CFG["database"]  # expect YAML to have a 'database' section

#     def get_db_connection(self):
#      cfg = self.db_config
#      driver = cfg['driver']  # /opt/homebrew/lib/libmsodbcsql.18.dylib
#     # Use host,port — no "tcp:" prefix needed for pyodbc
#      server = f"{cfg['server']},{cfg.get('port', 1433)}"
#      conn_str = (
#         f"DRIVER={driver};"
#         f"SERVER={server};"
#         f"DATABASE={cfg['database']};"
#         f"UID={cfg['username']};"
#         f"PWD={cfg['password']};"
#         "Encrypt=Yes;"
#         "TrustServerCertificate=Yes;"
#         "Connection Timeout=10;"
#      )
#      print("Connecting with:", conn_str.replace(cfg['password'], "***"))
#      return pyodbc.connect(conn_str)

  
  
#     def check_last_date(self):
#         """
#         Returns False if the most recent date in DB equals today's date; True otherwise.
#         """
#         query = """
#             SELECT TOP 1 CurrentDate
#             FROM t_macro_econs_Treasury_Bills
#             ORDER BY CurrentDate DESC
#         """
#         # Use context manager so connections are always closed
#         with self.get_db_connection() as con:
#             cur = con.cursor()
#             cur.execute(query)
#             row = cur.fetchone()

#         # row can be None; row[0] is expected to be a date/datetime
#         if row:
#             latest_date = row[0].date() if hasattr(row[0], "date") else row[0]
#             if latest_date == datetime.now().date():
#                 return False
#         return True

#     def write_tb_to_db(self, rows):
#         query = '''
#             INSERT INTO t_macro_econs_Treasury_Bills(
#                 IssueDate,
#                 Tender,
#                 SecurityType,
#                 DiscountRate,
#                 InterestRate
#             )
#             VALUES (?, ?, ?, ?, ?);
#         '''
#         try:
#             with self.get_db_connection() as con:
#                 cur = con.cursor()
#                 cur.executemany(query, rows)
#                 con.commit()
#         except pyodbc.Error as e:
#             print(f"Error writing into treasury bills database: {e}")
#             raise

#     def get_tbill_rates(self):
#         # 1) Skip if today's data already present
#         if not self.check_last_date():
#             return
#         # 2) Only run on Mondays
#         if datetime.now().weekday() != 2:
#             return

#         r = requests.get(self.url, headers=self.headers, timeout=10)
#         r.raise_for_status()

#         soup = BeautifulSoup(r.text, 'html.parser')
#         table = soup.find(name='table', id='table_1')
#         if not table:
#             raise ValueError("No table found in response")

#         rows = []
#         tbody = table.find('tbody')
#         if not tbody:
#             raise ValueError("No <tbody> found in table")

#         # If you only want the first 3 rows, keep limit=3; otherwise remove it
#         for tr in tbody.find_all('tr'):  # or add: limit=3
#             cols = [td.get_text(strip=True) for td in tr.find_all('td')]
#             if cols:
#                 # Optional: ensure exactly 5 columns, skip malformed rows
#                 if len(cols) >= 5:
#                     rows.append(cols[:5])

#         if rows:
#             self.write_tb_to_db(rows)
#             self.last_run_date = datetime.now().date()

#     def run(self):
#         # Background loop (if you spawn this on a thread)
#         while True:
#             now = datetime.now()
#             day = now.weekday()  # <-- call it!
#             if self.last_run_date != now.date() and day == 2:
#                 if now.hour >= 17:
#                     self.get_tbill_rates()
#                     time.sleep(604800)  # 1 week
#                 else:
#                     time.sleep(3600)   
#             elif self.last_run_date != now.date() and day !=  2:
#                 time.sleep(86400)     


# if __name__ == "__main__":
#     t = TreasuryBillRates()
#     with t.get_db_connection() as con:
#         v = con.cursor().execute("SELECT @@VERSION").fetchone()[0]
#         print("Connected! @@VERSION =", v)