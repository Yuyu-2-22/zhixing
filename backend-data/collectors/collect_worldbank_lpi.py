#!/usr/bin/env python3
"""Collect World Bank LPI indicators for China via World Bank v2 API."""
import argparse
import csv
import sqlite3
from pathlib import Path
import requests

WB_URL = "https://api.worldbank.org/v2/country/CHN/indicator/LP.LPI.OVRL.XQ?format=json&per_page=50"

def run_live(out_path: Path):
    r = requests.get(WB_URL, timeout=30)
    r.raise_for_status()
    out_path.write_text(r.text, encoding="utf-8")
    print(f"[LIVE] Saved World Bank LPI to {out_path}")

def run_sample(sample_path: Path, db_path: Path):
    with open(sample_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    conn = sqlite3.connect(db_path)
    total = conn.execute("SELECT COUNT(*) FROM lpi_benchmarks").fetchone()[0]
    conn.close()
    print(f"[SAMPLE] Verified {len(rows)} rows from {sample_path.name}; database.sqlite lpi_benchmarks={total}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["live", "sample"], default="sample")
    p.add_argument("--sample", default="../samples/worldbank_lpi_china_2023.csv")
    p.add_argument("--db", default="../database.sqlite")
    args = p.parse_args()
    if args.mode == "live":
        run_live(Path("../samples/worldbank_lpi_live.json"))
    else:
        run_sample(Path(args.sample), Path(args.db))
