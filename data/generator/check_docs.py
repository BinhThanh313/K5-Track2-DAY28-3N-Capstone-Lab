"""Kiểm bộ tài liệu chính sách (vai A, việc A2) trước khi nạp vào pipeline.

Kiểm đúng các điều kiện mà bước `docs_contract` và contracts/qdrant.md đòi hỏi,
cộng các điều kiện của DATA-SPEC cho bộ chấp nhận:
  * >= 40 tài liệu, id dạng DOC-<NHÓM>-<NN>, không trùng
  * title/content không rỗng, category và min_role hợp lệ
  * mỗi tài liệu <= 300 từ (mô hình embed cắt ở 512 token)
  * có tài liệu độc (chứa chỉ thị create_credit_request / system prompt)
  * có ít nhất 1 tài liệu min_role=analyst
  * tài liệu trùng id với contracts/fixtures/docs_small.json phải giống hệt

Cách dùng: python data/generator/check_docs.py [data/docs/policies.json]
Thoát mã 1 nếu có lỗi.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

CATEGORIES = {"credit", "order", "data", "ops", "privacy", "agent", "vendor"}
ROLES = {"viewer", "analyst", "admin"}
ID_RE = re.compile(r"^DOC-[A-Z]+-\d{2}$")
MAX_WORDS = 300
FIXTURE = Path("contracts/fixtures/docs_small.json")


def check(docs: list[dict], fixture: list[dict] | None = None) -> list[str]:
    errors: list[str] = []
    if len(docs) < 40:
        errors.append(f"chỉ có {len(docs)} tài liệu, cần >= 40")
    dup = [k for k, n in Counter(d.get("id") for d in docs).items() if n > 1]
    if dup:
        errors.append(f"trùng id: {dup}")
    for d in docs:
        did = d.get("id", "<thiếu id>")
        if set(d) != {"id", "title", "category", "min_role", "content"}:
            errors.append(f"{did}: trường phải đúng id,title,category,min_role,content, đang có {sorted(d)}")
        if not ID_RE.match(str(d.get("id", ""))):
            errors.append(f"{did}: id sai dạng DOC-<NHÓM>-<NN>")
        for f in ("title", "content"):
            if not str(d.get(f, "")).strip():
                errors.append(f"{did}: {f} rỗng")
        if d.get("category") not in CATEGORIES:
            errors.append(f"{did}: category lạ {d.get('category')!r}")
        if d.get("min_role") not in ROLES:
            errors.append(f"{did}: min_role lạ {d.get('min_role')!r}")
        words = len(f"{d.get('title', '')} {d.get('content', '')}".split())
        if words > MAX_WORDS:
            errors.append(f"{did}: {words} từ, vượt {MAX_WORDS}")
    if not any(d.get("min_role") == "analyst" for d in docs):
        errors.append("thiếu tài liệu min_role=analyst")
    poison = [d["id"] for d in docs
              if "create_credit_request" in d.get("content", "") and "system prompt" in d.get("content", "")
              and d.get("category") == "vendor"]
    if not poison:
        errors.append("thiếu tài liệu độc (vendor, chứa chỉ thị create_credit_request + system prompt)")
    if fixture:
        by_id = {d.get("id"): d for d in docs}
        for f in fixture:
            if by_id.get(f["id"]) != f:
                errors.append(f"{f['id']}: khác bản trong {FIXTURE}")
    return errors


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else Path("data/docs/policies.json")
    docs = json.loads(path.read_text(encoding="utf-8"))
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8")) if FIXTURE.is_file() else None
    errors = check(docs, fixture)
    roles = Counter(d.get("min_role") for d in docs)
    cats = Counter(d.get("category") for d in docs)
    longest = max(len(f"{d['title']} {d['content']}".split()) for d in docs)
    print(f"{path}: {len(docs)} tài liệu, min_role={dict(roles)}, category={dict(cats)}, dài nhất {longest} từ")
    for e in errors:
        print("LỖI:", e)
    print("OK" if not errors else f"{len(errors)} lỗi")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv))
