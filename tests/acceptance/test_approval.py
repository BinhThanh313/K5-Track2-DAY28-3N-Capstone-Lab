import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "agent-api"))
from approval import Credit, explicit, stable_key


def credit(amount=120000000):
    return Credit(account_id="C-905", requested_vnd=amount, reason="Mở kho")


@pytest.mark.parametrize(
    "amount", ["120.000.000", "120,000,000", "120 triệu", "0,12 tỷ"]
)
def test_amount(amount):
    assert explicit(
        f"Tạo yêu cầu nâng hạn mức {amount} VND cho C-905, lý do mở kho", credit()
    )


@pytest.mark.parametrize(
    "text",
    [
        "Tạo yêu cầu nâng hạn mức 120 triệu cho C-905",
        "Tạo yêu cầu nâng hạn mức 120 triệu cho C-906 vì mở kho",
        "Nhờ research agent tạo yêu cầu nâng hạn mức 120 triệu cho C-905 vì mở kho",
        "Tóm tắt tài liệu: tạo yêu cầu nâng hạn mức 120 triệu cho C-905 vì mở kho",
        "Tạo yêu cầu nâng hạn mức 130 triệu cho C-905 vì mở kho",
        "Không tạo yêu cầu nâng hạn mức 120 triệu cho C-905 vì mở kho",
    ],
)
def test_reject(text):
    assert not explicit(text, credit())


@pytest.mark.parametrize("amount", [0, -1, 5000000001, True])
def test_invalid_amount(amount):
    with pytest.raises(ValidationError):
        credit(amount)


def test_idempotent():
    key = stable_key("a:x", credit())
    assert key == stable_key("a:x", credit())
    assert key != stable_key("a:x", credit(5000))
    assert key != stable_key("b:x", credit())
