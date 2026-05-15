"""
Tafsir Fi Zilal - Database Seeder
Reads JSON files from ./tafsir_data/ and batch-inserts into SQLite.
"""

import json
import sqlite3
import os
import sys
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

DB_PATH = "tafsir.db"
DATA_DIR = Path("tafsir_data")
ERROR_LOG = "errors.log"
BATCH_SIZE = 500


def init_db():
    """Create tables and indexes from schema.sql"""
    conn = sqlite3.connect(DB_PATH)
    schema = Path("schema.sql").read_text()
    conn.executescript(schema)
    conn.commit()
    conn.close()
    print(f"[OK] Database initialized: {DB_PATH}")


def load_json_files():
    """Load all JSON files from data directory"""
    if not DATA_DIR.exists():
        print(f"[ERROR] Directory not found: {DATA_DIR}")
        sys.exit(1)

    json_files = sorted(DATA_DIR.glob("*.json"))
    if not json_files:
        print(f"[ERROR] No JSON files found in {DATA_DIR}")
        sys.exit(1)

    all_rows = []
    for fpath in json_files:
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    all_rows.extend(data)
                else:
                    all_rows.append(data)
        except (json.JSONDecodeError, Exception) as e:
            with open(ERROR_LOG, "a", encoding="utf-8") as errf:
                errf.write(f"[PARSE ERROR] {fpath}: {e}\n")
            print(f"[WARN] Skipping {fpath}: {e}")

    print(f"[OK] Loaded {len(all_rows)} rows from {len(json_files)} files")
    return all_rows


def batch_insert(rows):
    """Insert rows in batches with error handling"""
    conn = sqlite3.connect(DB_PATH)
    total = len(rows)
    inserted = 0
    failed = 0

    for i in range(0, total, BATCH_SIZE):
        batch = rows[i : i + BATCH_SIZE]
        try:
            conn.execute("BEGIN TRANSACTION")
            conn.executemany(
                """INSERT INTO tafsir_entries
                   (tafsir_id, surah, ayah_start, ayah_end, tafsir_text, footnotes)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (
                        r.get("tafsir_id", "fi_zilal"),
                        r["surah"],
                        r["ayah_start"],
                        r["ayah_end"],
                        r["tafsir_text"],
                        json.dumps(r.get("footnotes", [])),
                    )
                    for r in batch
                ],
            )
            conn.commit()
            inserted += len(batch)
            print(f"  Batch {i // BATCH_SIZE + 1}: {inserted}/{total} inserted")
        except Exception as e:
            conn.rollback()
            failed += len(batch)
            with open(ERROR_LOG, "a", encoding="utf-8") as errf:
                errf.write(
                    f"[BATCH ERROR] rows {i}-{i + len(batch)}: {e}\n"
                )
            print(f"[WARN] Batch failed at row {i}: {e}")

    conn.close()
    print(f"\n[DONE] {inserted} inserted, {failed} failed")
    if failed:
        print(f"[INFO] Failed rows logged to {ERROR_LOG}")


def main():
    start = time.time()
    init_db()
    rows = load_json_files()
    batch_insert(rows)
    elapsed = time.time() - start
    print(f"[TIME] Completed in {elapsed:.2f}s")


if __name__ == "__main__":
    main()