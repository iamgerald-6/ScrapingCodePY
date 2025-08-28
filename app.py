# app.py
import logging
from flask import Flask, jsonify,request
from  InterestRate import InterbankWeeklyInterestRates
# from tbill import TreasuryBillRates
from flask_cors import CORS
from RawNPL import  DatabaseWriter, CFG
import threading, os, time, logging
from Gdp import download_latest_qgdpe_excel, clean_qgdpe, GDPDatabaseWriter
import traceback

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s in %(name)s: %(message)s'
)
app = Flask(__name__)
CORS(app)

def start_qgdpe_extraction():
    def worker():
        try:
            file = download_latest_qgdpe_excel()
            if not file:
                print("⚠️ No QGDPE Excel file found.")
                return
            db_config = CFG["database"]
            gdp_writer = GDPDatabaseWriter(db_config, "t_npl_raw_GDP")
            gdp_writer.run(clean_qgdpe, None)

        except Exception as e:
            print(f"❌ QGDPE extraction failed: {e}")
            traceback.print_exc()
    threading.Thread(target=worker, name="qgdpeWorker", daemon=True).start()

def start_interest_rate(start_scheduler=True, run_once=False):
    tb = InterbankWeeklyInterestRates()
    if run_once:
        threading.Thread(target=tb.get_weekly_rates, name="interestatesOnce", daemon=True).start()
    if start_scheduler:
        threading.Thread(target=tb.run, name="interestRateWorker", daemon=True).start()

def start_summary_scheduler():
    def worker():
        try:
            db_writer = DatabaseWriter(CFG["database"], None, None)
            db_writer.run()
        except Exception as e:
            print(f"❌ Summary scheduler failed: {e}")
            import traceback; traceback.print_exc()

    threading.Thread(target=worker, name="summaryScheduler", daemon=True).start()
    
if __name__ == "__main__":
    if os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        # start_interest_rate()
        start_qgdpe_extraction()
        start_summary_scheduler()
    app.run(debug=True, host="0.0.0.0", port=5001, use_reloader=True)


   
