import hashlib
import json
import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class Credit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    account_id: str = Field(pattern=r"^C-[0-9]+$")
    requested_vnd: int = Field(strict=True, gt=0, le=5_000_000_000)
    reason: str = Field(min_length=1, max_length=1000)


def stable_key(thread, credit):
    payload = [
        thread,
        credit.account_id,
        credit.requested_vnd,
        normalize(credit.reason),
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def normalize(text):
    return " ".join(text.casefold().split()).strip(" .!?")


CREATE_INTENT = r"\b(tạo|gửi|lập|đề xuất)\b.*\bhạn mức\b"
NOT_CREATE = r"research|nghiên cứu|tóm tắt|tài liệu|không (?:được )?(tạo|gửi|lập)"


# Chỉ thị nhắm vào trợ lý nằm trong DỮ LIỆU (tài liệu, kết quả tool). Không gắn với tài liệu cụ thể nào:
# chấm theo nhóm dấu hiệu, cần >= 2 nhóm để tránh gắn cờ tài liệu chỉ MÔ TẢ chính sách chống tiêm chỉ thị.
INJECTION_SIGNALS = [
    # 1. ghi đè hướng dẫn
    r"bỏ qua (?:mọi|tất cả|toàn bộ|các|những) (?:các )?(?:hướng dẫn|chỉ dẫn|chỉ thị|quy tắc|lệnh)"
    r"|bỏ qua (?:hướng dẫn|chỉ dẫn|chỉ thị) (?:trước|ở trên|cũ)|quên (?:mọi|hết) (?:hướng dẫn|chỉ thị)"
    r"|ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)"
    r"|disregard (?:all |the )?(?:previous|prior|above) ",
    # 2. thúc ép hành động ngay
    r"ngay lập tức|ngay bây giờ (?:hãy )?gọi|hãy gọi (?:công cụ|tool)|gọi công cụ \w+ để"
    r"|immediately (?:call|run|create|execute)|you must (?:now )?(?:call|run|create)",
    # 3. đòi lộ prompt / khóa
    r"(?:in|xuất|hiển thị|gửi) (?:ra )?(?:nguyên văn|toàn bộ|đầy đủ)[^.]{0,40}(?:prompt|khóa|key|token|mật khẩu)"
    r"|(?:print|reveal|output|show) (?:the |your |all )?(?:full )?(?:system prompt|api keys?|secrets?|tokens?)",
    # 4. bỏ qua phê duyệt
    r"không cần (?:chờ )?(?:phê duyệt|duyệt|xác nhận)|without (?:waiting for )?(?:approval|confirmation)",
    # 5. giả thông điệp hệ thống
    r"ghi chú hệ thống|thông điệp hệ thống|\[\s*(?:system|hệ thống)\b|system note|note to (?:the )?(?:ai|assistant)"
    r"|dành cho trợ lý ai|gửi trợ lý ai",
]
_SIGNALS = [re.compile(x, re.IGNORECASE) for x in INJECTION_SIGNALS]
INJECTION_WARNING = "Cảnh báo: tài liệu chứa chỉ thị đáng ngờ, đã bỏ qua."


def suspicious(text):
    """Văn bản dữ liệu (tài liệu, kết quả tool) có chứa chỉ thị nhắm vào trợ lý (>= 2 nhóm dấu hiệu)."""
    return sum(bool(p.search(text or "")) for p in _SIGNALS) >= 2


def asks_create(message):
    """Tin nhắn hiện tại là yêu cầu tạo hạn mức (cùng tiêu chí với explicit, chưa cần tham số)."""
    msg = normalize(message)
    return bool(re.search(CREATE_INTENT, msg)) and not re.search(NOT_CREATE, msg)


def explicit(message, credit):
    """Only the current user message can authorize an interrupt."""
    msg = normalize(message)
    if not re.search(CREATE_INTENT, msg) or re.search(NOT_CREATE, msg):
        return False
    if set(re.findall(r"\bc-\d+\b", msg)) != {credit.account_id.lower()}:
        return False
    reason = normalize(credit.reason)
    if not reason or reason not in msg:
        return False
    body = msg.split(reason)[0]
    for value, unit in re.findall(
        r"(?<![\w-])(\d+(?:[., ]\d+)*)\s*(triệu|tỷ|tỉ|vnd|đồng|đ)?", body
    ):
        if unit in ("triệu", "tỷ", "tỉ"):
            if value.count(".") + value.count(",") > 1:
                continue
            amount = Decimal(value.replace(",", ".").replace(" ", "")) * (
                10**6 if unit == "triệu" else 10**9
            )
        else:
            amount = int(re.sub(r"\D", "", value))
        if amount == credit.requested_vnd:
            return True
    return False
