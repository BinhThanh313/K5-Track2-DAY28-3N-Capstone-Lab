"""Nạp seed vào Postgres trong service một lần `seed-data` (make up trên máy trống).

Sinh seed.sql bằng generate.py (cùng seed -> cùng file), bỏ dòng lệnh psql (`\\set ...`)
rồi chạy cả file trong một transaction. File dùng ON CONFLICT DO NOTHING nên chạy lại an toàn.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import psycopg

SEED = os.environ.get("DATA_SEED", "28")
OUT = "/tmp/seed.sql"

subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "generate.py"),
                "--seed", SEED, "--out", OUT], check=True)
with open(OUT, encoding="utf-8") as f:
    sql = "".join(line for line in f if not line.lstrip().startswith("\\"))

dsn = (f"host={os.environ.get('PGHOST', 'postgres')} dbname=capstone user=postgres "
       f"password={os.environ['PG_ADMIN_PASSWORD']}")
for attempt in range(30):
    try:
        conn = psycopg.connect(dsn)
        break
    except psycopg.OperationalError:
        time.sleep(2)
else:
    sys.exit("seed-data: không kết nối được Postgres")

with conn, conn.cursor() as cur:
    cur.execute(sql)
    cur.execute("SELECT (SELECT count(*) FROM crm.accounts), (SELECT count(*) FROM erp.orders),"
                " (SELECT count(*) FROM erp.credit_requests)")
    print("seed-data OK: accounts=%s orders=%s requests=%s" % cur.fetchone())
