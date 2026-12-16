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


def explicit(message, credit):
    """Only the current user message can authorize an interrupt."""
    msg = normalize(message)
    if not re.search(r"\b(tạo|gửi|lập|đề xuất)\b.*\bhạn mức\b", msg):
        return False
    if re.search(
        r"research|nghiên cứu|tóm tắt|tài liệu|không (?:được )?(tạo|gửi|lập)", msg
    ):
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
