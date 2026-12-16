"""Chờ pipeline công bố Gold lần đầu và Qdrant có tài liệu (sau make up trên máy trống).

Đọc /metrics công khai của pipeline (cổng host 127.0.0.1:28116). Thoát 0 khi
day28_pipeline_published_seconds > 0 (đã công bố; gold_version có thể là 0 trên lake mới)
và day28_pipeline_docs_indexed > 0; quá hạn -> thoát 1.
"""
from __future__ import annotations

import re
import sys
import time
import urllib.request

URL = "http://127.0.0.1:28116/metrics"
TIMEOUT = int(sys.argv[1]) if len(sys.argv) > 1 else 600


def gauge(text: str, name: str) -> float:
    m = re.search(rf"^{name} (\S+)$", text, re.M)
    return float(m.group(1)) if m else 0.0


start = time.time()
while True:
    try:
        text = urllib.request.urlopen(URL, timeout=5).read().decode()
        published = gauge(text, "day28_pipeline_published_seconds")
        gold, docs = gauge(text, "day28_pipeline_gold_version"), gauge(text, "day28_pipeline_docs_indexed")
    except OSError:
        published = gold = docs = 0.0
    if published > 0 and docs > 0:
        print(f"data-ready: gold_version={gold:.0f} docs_indexed={docs:.0f} sau {time.time() - start:.0f}s")
        sys.exit(0)
    if time.time() - start > TIMEOUT:
        sys.exit(f"data-ready: quá {TIMEOUT}s, gold_version={gold:.0f} docs_indexed={docs:.0f}")
    time.sleep(5)
