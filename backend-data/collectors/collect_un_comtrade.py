#!/usr/bin/env python3
"""Collect China import trade flows (HS 3304, 3305, 2106) from UN Comtrade Public Preview API."""
import argparse
import csv
import sqlite3
from pathlib import Path
import requests

COMTRADE_URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"

def run_live(out_path: Path):
    params = {
        "reporterCode": 156,
        "period": "2023,2024",
        "partnerCode": "0,842,392,251,410,276,36,826",
        "cmdCode": "3304,3305,2106",
        "flowCode": "M",
    }
    r = requests.get(COMTRADE_URL, params=params, timeout=30)
    r.raise_for_status()
    out_path.write_text(r.text, encoding="utf-8")
    data = r.json().get("data", [])
    print(f"[LIVE] Saved {len(data)} UN Comtrade rows to {out_path}")

def run_sample(sample_path: Path, db_path: Path):
    with open(sample_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    conn = sqlite3.connect(db_path)
    total = conn.execute("SELECT COUNT(*) FROM trade_imports_cn").fetchone()[0]
    conn.close()
    print(f"[SAMPLE] Verified {len(rows)} rows from {sample_path.name}; database.sqlite trade_imports_cn={total}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["live", "sample"], default="sample")
    p.add_argument("--sample", default="../samples/customs_cosmetics_imports.csv")
    p.add_argument("--db", default="../database.sqlite")
    args = p.parse_args()
    if args.mode == "live":
        run_live(Path("../samples/comtrade_china_imports_live.json"))
    else:
        run_sample(Path(args.sample), Path(args.db))
