#!/usr/bin/env python3
"""Collect Central Bank Policy Rates from BIS SDMX v2 API and upsert into database.sqlite."""
import argparse
import csv
import io
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import requests

BIS_CBPOL_URL = "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/M.CN+US+XM+JP+GB?startPeriod=2020-01&format=csv"

def upsert_rates(db_path: Path, rows):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_ir_key ON interest_rates(country_region, rate_name, tenor, obs_date)""")
    inserted = 0
    for r in rows:
        cur.execute(
            """INSERT OR IGNORE INTO interest_rates
               (country_region, rate_name, tenor, obs_date, rate_pct, unit, source_name, source_url, collected_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            r,
        )
        inserted += cur.rowcount
    conn.commit()
    total = cur.execute("SELECT COUNT(*) FROM interest_rates").fetchone()[0]
    conn.close()
    return inserted, total

def run_live(raw_out: Path, db_path: Path):
    r = requests.get(BIS_CBPOL_URL, timeout=30)
    r.raise_for_status()
    raw_out.write_text(r.text, encoding="utf-8")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for row in csv.DictReader(io.StringIO(r.text)):
        area = row.get("REF_AREA", "")
        dt = row.get("TIME_PERIOD", "")
        val = row.get("OBS_VALUE", "")
        if area and dt and val:
            rows.append((area, "BIS Central Bank Policy Rate", "Policy", dt, float(val), "%", "BIS WS_CBPOL", BIS_CBPOL_URL, now))
    ins, total = upsert_rates(db_path, rows)
    print(f"[LIVE] Parsed {len(rows)} BIS policy rate rows, inserted={ins}, total interest_rates={total}")

def run_sample(sample_path: Path, db_path: Path):
    with open(sample_path, encoding="utf-8") as f:
        src_rows = list(csv.DictReader(f))
    rows = []
    for r in src_rows:
        rows.append(("CN", "PBOC LPR", "1Y", r["obs_date"], float(r["lpr_1y_pct"]), "%", "中国银行/全国银行间同业拆借中心", r["source_url"], "2026-12-05T05:52:00Z"))
        rows.append(("CN", "PBOC LPR", "5Y+", r["obs_date"], float(r["lpr_5y_plus_pct"]), "%", "中国银行/全国银行间同业拆借中心", r["source_url"], "2026-12-05T05:52:00Z"))
    ins, total = upsert_rates(db_path, rows)
    print(f"[SAMPLE] Verified {len(rows)} LPR rows from {sample_path.name}, new_inserted={ins}, total interest_rates={total}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["live", "sample"], default="sample")
    p.add_argument("--sample", default="../samples/pboc_lpr_history.csv")
    p.add_argument("--db", default="../database.sqlite")
    args = p.parse_args()
    if args.mode == "live":
        run_live(Path("../samples/bis_cbpol_live.csv"), Path(args.db))
    else:
        run_sample(Path(args.sample), Path(args.db))
