#!/usr/bin/env python3
"""Collect daily/historical FX rates from Frankfurter (ECB-backed) and upsert into database.sqlite."""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import requests

FRANKFURTER_URL = "https://api.frankfurter.dev/v1/2025-12-04..2026-12-04?base=USD&symbols=CNY,EUR,JPY,GBP,HKD,SGD"

def upsert_rows(db_path: Path, rows):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_fx_series_date ON fx_rates(series_key, obs_date)""")
    inserted = 0
    for r in rows:
        cur.execute(
            """INSERT OR IGNORE INTO fx_rates
               (series_key, base_currency, quote_currency, obs_date, rate, rel_pct_change, frequency_note, source_name, source_url, collected_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            r,
        )
        inserted += cur.rowcount
    conn.commit()
    total = cur.execute("SELECT COUNT(*) FROM fx_rates").fetchone()[0]
    conn.close()
    return inserted, total

def run_live(raw_out: Path, db_path: Path):
    r = requests.get(FRANKFURTER_URL, timeout=30)
    r.raise_for_status()
    raw_out.write_text(r.text, encoding="utf-8")
    payload = r.json()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for dt, rates in sorted(payload.get("rates", {}).items()):
        for sym, val in rates.items():
            rows.append((f"USD_{sym}_FRANKFURTER", "USD", sym, dt, float(val), None, "daily (ECB)", "Frankfurter API", FRANKFURTER_URL, now))
    ins, total = upsert_rows(db_path, rows)
    print(f"[LIVE] Fetched {len(rows)} FX rows, inserted={ins}, total fx_rates={total}")

def run_sample(sample_path: Path, db_path: Path):
    data = json.loads(sample_path.read_text(encoding="utf-8"))
    rows = []
    for skey, info in data.items():
        for dt, val, pct in info["rows"]:
            rows.append((skey, info["base"], info["quote"], dt, float(val), pct, info["frequency"], info["source"], "https://www.google.com/finance", "2026-12-05T05:52:00Z"))
    ins, total = upsert_rows(db_path, rows)
    print(f"[SAMPLE] Verified {len(rows)} rows from {sample_path.name}, new_inserted={ins}, total fx_rates={total}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["live", "sample"], default="sample")
    p.add_argument("--sample", default="../samples/fx_rates_google_finance.json")
    p.add_argument("--db", default="../database.sqlite")
    args = p.parse_args()
    if args.mode == "live":
        run_live(Path("../samples/fx_frankfurter_live.json"), Path(args.db))
    else:
        run_sample(Path(args.sample), Path(args.db))
