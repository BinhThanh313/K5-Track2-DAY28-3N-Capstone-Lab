"""Theo dõi các bước sau bronze đã bắt kịp chưa, để DAG không bị kẹt sau một lỗi tạm thời.

DAG dừng sớm khi bronze không có sự kiện mới. Nếu lượt trước lỗi tạm thời ở silver/gold/publish
(500, đã hết retry), các lượt sau sẽ dừng sớm mãi. bronze trả thêm `pending=true` khi:
  - silver chưa xử lý version bronze/cdc hiện tại, hoặc
  - contract ĐẠT cho Silver hiện tại nhưng gold chưa tính từ đúng Silver đó, hoặc
  - có version Gold mới hơn version đã công bố.
Contract VI PHẠM thì không pending: chờ nguồn được sửa (sự kiện CDC mới), tránh DAG đỏ mỗi phút.
"""

from __future__ import annotations

from .. import lake

SILVER_STATE = "state/silver.json"
GOLD_STATE = "state/gold.json"


def record_silver(bronze_version: int | None) -> None:
    lake.put_json(SILVER_STATE, {"bronze_version": bronze_version})


def record_gold(silver_versions: dict[str, int | None]) -> None:
    lake.put_json(GOLD_STATE, {"silver_versions": silver_versions})


def downstream_pending() -> bool:
    from .contract import passed_for_current_silver, silver_versions
    from .gold import SOURCE_TABLES
    from .publish import manifest

    bronze_v = lake.version("bronze/cdc")
    if bronze_v is None:
        return False
    s = lake.get_json(SILVER_STATE)
    if not s or s.get("bronze_version") != bronze_v:
        return True
    current = silver_versions(SOURCE_TABLES)
    if passed_for_current_silver("contract", SOURCE_TABLES):
        g = lake.get_json(GOLD_STATE)
        if not g or g.get("silver_versions") != current:
            return True
    gold_v = lake.version("gold/account_facts")
    m = manifest()
    return gold_v is not None and (not m or m.get("gold_version") != gold_v)
