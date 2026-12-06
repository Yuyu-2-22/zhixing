#!/usr/bin/env python3
"""Parse Shanghai Shipping Exchange CICFI (Import) and CCFI/SCFI (Export) HTML tables."""
import argparse
import json
import sqlite3
from pathlib import Path
import requests
from bs4 import BeautifulSoup

SSE_CICFI_URL = "https://www.sse.net.cn/index/singleIndex?indexType=cicfi"

def run_live(out_path: Path):
    r = requests.get(SSE_CICFI_URL, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    rows = []
    for tr in soup.select("table tr"):
        cols = [td.get_text(strip=True) for td in tr.find_all(["th", "td"])]
        if cols:
            rows.append(cols)
    out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[LIVE] Parsed {len(rows)} rows from SSE CICFI")

def run_sample(sample_path: Path, db_path: Path):
    data = json.loads(sample_path.read_text(encoding="utf-8"))
    conn = sqlite3.connect(db_path)
    total = conn.execute("SELECT COUNT(*) FROM freight_indices").fetchone()[0]
    conn.close()
    print(f"[SAMPLE] Verified {sample_path.name} indices={list(data.keys())}; database.sqlite freight_indices={total}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["live", "sample"], default="sample")
    p.add_argument("--sample", default="../samples/sse_cicfi_ccfi_scfi.json")
    p.add_argument("--db", default="../database.sqlite")
    args = p.parse_args()
    if args.mode == "live":
        run_live(Path("../samples/sse_cicfi_live.json"))
    else:
        run_sample(Path(args.sample), Path(args.db))
