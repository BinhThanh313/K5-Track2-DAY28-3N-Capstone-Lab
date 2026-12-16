"""Bộ sinh dữ liệu nguồn XÁC ĐỊNH cho Day 28 (vai A, việc A1).

Cùng seed -> cùng từng byte của seed.sql (cùng sha256). Không dùng giờ hệ thống,
hash() của Python hay thứ tự set/dict không ổn định: mọi giá trị chỉ đến từ
random.Random(seed) và một mốc thời gian cố định.

Sinh ra (mặc định): 200 khách (8 vùng), 2000 đơn, 300 yêu cầu hạn mức, tôn trọng
trần hạn mức theo phân khúc (sme 400 triệu, mid 2 tỷ, enterprise 10 tỷ).

Cách dùng:
    python data/generator/generate.py                       # seed từ DATA_SEED hoặc 28
    python data/generator/generate.py --seed 7 --out data/out/seed.sql
    python data/generator/generate.py --accounts 10 --orders 30 --requests 5
In ra sha256 của file để so sánh hai lần chạy.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Hằng số nghiệp vụ (khớp contracts/schema.sql, docs/DEFINITIONS.md)
# ---------------------------------------------------------------------------
MILLION = 1_000_000
SEGMENT_CAP = {"sme": 400 * MILLION, "mid": 2_000 * MILLION, "enterprise": 10_000 * MILLION}
# (hạn mức thấp nhất, bước làm tròn) theo phân khúc; cao nhất = trần
SEGMENT_CREDIT = {
    "sme": (50 * MILLION, 10 * MILLION),
    "mid": (300 * MILLION, 50 * MILLION),
    "enterprise": (1_000 * MILLION, 100 * MILLION),
}
# Giá trị một đơn (thấp, cao) theo phân khúc, bội 1.000.000
SEGMENT_ORDER = {
    "sme": (5 * MILLION, 80 * MILLION),
    "mid": (20 * MILLION, 400 * MILLION),
    "enterprise": (100 * MILLION, 2_500 * MILLION),
}
MAX_REQUEST_VND = 5_000 * MILLION  # giới hạn của create_credit_request (API-SPEC)

REGIONS = [
    "Hà Nội", "TP. Hồ Chí Minh", "Đà Nẵng", "Hải Phòng",
    "Cần Thơ", "Bình Dương", "Đồng Nai", "Quảng Ninh",
]
SEGMENTS = [("sme", 50), ("mid", 35), ("enterprise", 15)]
ACCOUNT_STATUS = [("active", 75), ("paused", 15), ("pending", 10)]
ORDER_STATUS = [("paid", 50), ("confirmed", 35), ("draft", 15)]
REQUEST_STATUS = [("submitted", 40), ("approved", 35), ("rejected", 25)]

LEGAL_FORMS = {
    "sme": ["Công ty TNHH", "Công ty TNHH MTV", "Công ty Cổ phần"],
    "mid": ["Công ty TNHH", "Công ty Cổ phần"],
    "enterprise": ["Công ty Cổ phần", "Tập đoàn"],
}
INDUSTRIES = [
    "Thiết bị Văn phòng", "Thực phẩm", "Cơ khí", "Nông sản", "Gỗ Nội thất", "Bao bì",
    "Vận tải", "Dược phẩm", "Xây dựng", "Dệt may", "Điện tử", "Thủy sản", "Phân bón",
    "Nhựa", "Thép", "Hóa chất", "Logistics", "Vật liệu Xây dựng", "Thương mại Tổng hợp",
    "Công nghệ Thông tin", "Giấy", "Cà phê", "Điện máy", "Thiết bị Y tế",
]
PROPER_NAMES = [
    "Minh An", "Phú Gia", "Hải Long", "Tây Đô", "Thuận An", "Biên Hòa", "Hạ Long",
    "An Khang", "Sài Gòn Xanh", "Sông Hàn", "Hoàng Phát", "Đại Việt", "Trường Thịnh",
    "Thành Công", "Nam Phong", "Bắc Sơn", "Kim Long", "Tân Phú", "Phúc Lộc", "Hưng Thịnh",
    "Vạn Xuân", "Đông Á", "Thiên Ân", "Quang Minh", "Bảo Châu", "Lạc Hồng", "Hòa Bình",
    "Sao Mai", "Ngọc Lan", "Việt Tiến", "Gia Bảo", "Hồng Hà", "Cửu Long", "Trí Đức",
    "Nhật Quang", "Phương Nam", "Đức Thành", "An Phát", "Mekong", "Trường Sơn",
]
REQUEST_REASONS = [
    "Mở rộng kênh phân phối khu vực",
    "Tăng tồn kho nguyên liệu cho mùa cao điểm",
    "Đầu tư dây chuyền sản xuất mới",
    "Đáp ứng đơn hàng xuất khẩu lớn",
    "Bổ sung vốn lưu động cuối năm",
    "Mở thêm chi nhánh mới",
    "Thu mua nguyên liệu theo mùa vụ",
    "Ký hợp đồng cung ứng dài hạn với đối tác",
    "Nâng cấp kho bãi và phương tiện vận chuyển",
    "Tham gia dự án đấu thầu công trình",
]

# Mốc thời gian cố định (không dùng now()) -> dữ liệu xác định
ANCHOR = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
HISTORY_DAYS = 365


# ---------------------------------------------------------------------------
# Hàm phụ
# ---------------------------------------------------------------------------
def pick(rng: random.Random, weighted: list[tuple[str, int]]) -> str:
    values, weights = zip(*weighted)
    return rng.choices(values, weights=weights, k=1)[0]


def money(rng: random.Random, low: int, high: int, step: int = MILLION) -> int:
    """Số tiền ngẫu nhiên trong [low, high], là bội của step."""
    return rng.randint(low // step, high // step) * step


def ts(rng: random.Random, start: datetime, max_days: float) -> datetime:
    """Một thời điểm sau start trong vòng max_days, làm tròn tới giây."""
    return start + timedelta(seconds=rng.randint(0, int(max_days * 86400)))


def iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def sql_str(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# Sinh dữ liệu
# ---------------------------------------------------------------------------
def gen_accounts(rng: random.Random, n: int) -> list[dict]:
    if n > 2 * len(INDUSTRIES) * len(PROPER_NAMES):
        raise ValueError("quá nhiều khách so với số tên có thể ghép")
    used: set[str] = set()
    rows = []
    for i in range(n):
        segment = pick(rng, SEGMENTS)
        while True:
            name = f"{rng.choice(LEGAL_FORMS[segment])} {rng.choice(INDUSTRIES)} {rng.choice(PROPER_NAMES)}"
            if name not in used:
                used.add(name)
                break
        low, step = SEGMENT_CREDIT[segment]
        rows.append({
            "id": f"C-{1001 + i}",
            "display_name": name,
            # 8 vùng chia vòng tròn để vùng nào cũng có khách, rồi xáo nhẹ bằng rng
            "region": REGIONS[(i + rng.randint(0, 1)) % len(REGIONS)],
            "segment": segment,
            "status": pick(rng, ACCOUNT_STATUS),
            "credit_vnd": money(rng, low, SEGMENT_CAP[segment], step),
            "updated_at": ts(rng, ANCHOR - timedelta(days=HISTORY_DAYS), HISTORY_DAYS),
        })
    return rows


def gen_orders(rng: random.Random, accounts: list[dict], n: int) -> list[dict]:
    # Khách lớn đặt nhiều đơn hơn; khách pending ít đơn
    weight = {"sme": 2, "mid": 3, "enterprise": 4}
    status_factor = {"active": 3, "paused": 2, "pending": 1}
    weights = [weight[a["segment"]] * status_factor[a["status"]] for a in accounts]
    rows = []
    for i in range(n):
        acc = rng.choices(accounts, weights=weights, k=1)[0]
        low, high = SEGMENT_ORDER[acc["segment"]]
        status = "draft" if acc["status"] == "pending" and rng.random() < 0.6 else pick(rng, ORDER_STATUS)
        ordered_at = ts(rng, ANCHOR - timedelta(days=HISTORY_DAYS), HISTORY_DAYS - 1)
        updated_at = ts(rng, ordered_at, 0 if status == "draft" else 20)
        rows.append({
            "id": f"O-{100001 + i}",
            "account_id": acc["id"],
            "amount_vnd": money(rng, low, high),
            "status": status,
            "ordered_at": ordered_at,
            "updated_at": min(updated_at, ANCHOR),
        })
    return rows


def gen_requests(rng: random.Random, accounts: list[dict], n: int) -> list[dict]:
    rows = []
    for i in range(n):
        acc = rng.choice(accounts)
        # đề nghị nâng 5%..30% hạn mức hiện tại, tối thiểu 10 triệu, tối đa 5 tỷ
        pct = rng.randint(5, 30) / 100
        requested = max(10 * MILLION, int(acc["credit_vnd"] * pct) // MILLION * MILLION)
        requested = min(requested, MAX_REQUEST_VND)
        rid = f"R-{100001 + i}"  # dải seed R-1xxxxx (quy ước trong contracts/schema.sql)
        status = pick(rng, REQUEST_STATUS)
        created_at = ts(rng, ANCHOR - timedelta(days=180), 179)
        updated_at = created_at if status == "submitted" else ts(rng, created_at, 7)
        rows.append({
            "id": rid,
            "account_id": acc["id"],
            "requested_vnd": requested,
            "reason": rng.choice(REQUEST_REASONS),
            "status": status,
            "idempotency_key": f"seed-{rid}",
            "created_at": created_at,
            "updated_at": min(updated_at, ANCHOR),
        })
    return rows


# ---------------------------------------------------------------------------
# Xuất SQL
# ---------------------------------------------------------------------------
def insert_block(table: str, columns: list[str], rows: list[dict], chunk: int = 500) -> list[str]:
    out = []
    for start in range(0, len(rows), chunk):
        part = rows[start:start + chunk]
        out.append(f"INSERT INTO {table} ({', '.join(columns)}) VALUES")
        lines = []
        for r in part:
            vals = []
            for c in columns:
                v = r[c]
                if isinstance(v, datetime):
                    vals.append(sql_str(iso(v)))
                elif isinstance(v, int):
                    vals.append(str(v))
                else:
                    vals.append(sql_str(v))
            lines.append("    (" + ", ".join(vals) + ")")
        out.append(",\n".join(lines))
        out.append("ON CONFLICT (id) DO NOTHING;")
        out.append("")
    return out


def render(seed: int, accounts: list[dict], orders: list[dict], requests: list[dict]) -> str:
    head = [
        "-- Sinh bởi data/generator/generate.py (vai A). KHÔNG sửa tay.",
        f"-- seed={seed} accounts={len(accounts)} orders={len(orders)} requests={len(requests)}",
        "-- Chạy SAU contracts/schema.sql, trong DB capstone. Idempotent (ON CONFLICT DO NOTHING).",
        "\\set ON_ERROR_STOP on",
        "",
        "BEGIN;",
        "",
    ]
    body = (
        insert_block("crm.accounts",
                     ["id", "display_name", "region", "segment", "status", "credit_vnd", "updated_at"],
                     accounts)
        + insert_block("erp.orders",
                       ["id", "account_id", "amount_vnd", "status", "ordered_at", "updated_at"],
                       orders)
        + insert_block("erp.credit_requests",
                       ["id", "account_id", "requested_vnd", "reason", "status", "idempotency_key",
                        "created_at", "updated_at"],
                       requests)
    )
    return "\n".join(head + body + ["COMMIT;", ""])


def validate(accounts: list[dict], orders: list[dict], requests: list[dict]) -> None:
    """Tự kiểm trước khi ghi: dữ liệu sinh ra phải hợp lệ theo DATA-SPEC."""
    ids = {a["id"] for a in accounts}
    assert len(ids) == len(accounts), "trùng id khách"
    assert len({a["display_name"] for a in accounts}) == len(accounts), "trùng tên khách"
    for a in accounts:
        assert 0 <= a["credit_vnd"] <= SEGMENT_CAP[a["segment"]], f"{a['id']} vượt trần"
        assert a["credit_vnd"] % MILLION == 0
    for o in orders:
        assert o["account_id"] in ids and o["amount_vnd"] >= 0 and o["amount_vnd"] % MILLION == 0
        assert o["updated_at"] >= o["ordered_at"]
    assert len({r["idempotency_key"] for r in requests}) == len(requests)
    for r in requests:
        assert r["account_id"] in ids and 0 < r["requested_vnd"] <= MAX_REQUEST_VND


def generate(seed: int, n_accounts: int, n_orders: int, n_requests: int) -> str:
    # Mỗi bảng một Random riêng suy ra từ seed: đổi số đơn không làm đổi danh sách khách.
    accounts = gen_accounts(random.Random(f"{seed}:accounts"), n_accounts)
    orders = gen_orders(random.Random(f"{seed}:orders"), accounts, n_orders)
    requests = gen_requests(random.Random(f"{seed}:requests"), accounts, n_requests)
    validate(accounts, orders, requests)
    return render(seed, accounts, orders, requests)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=int(os.environ.get("DATA_SEED") or 28))
    p.add_argument("--accounts", type=int, default=200)
    p.add_argument("--orders", type=int, default=2000)
    p.add_argument("--requests", type=int, default=300)
    p.add_argument("--out", type=Path, default=Path("data/out/seed.sql"))
    args = p.parse_args(argv)

    sql = generate(args.seed, args.accounts, args.orders, args.requests)
    data = sql.encode("utf-8")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)  # ghi bytes: luôn LF, không phụ thuộc hệ điều hành
    print(f"{hashlib.sha256(data).hexdigest()}  {args.out} (seed={args.seed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
