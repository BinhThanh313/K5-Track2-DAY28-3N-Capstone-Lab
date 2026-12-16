# data/ · dữ liệu nguồn và tài liệu chính sách (vai A)

| Đường dẫn | Việc | Nội dung |
|---|---|---|
| `generator/generate.py` | A1 | Bộ sinh **xác định**: 200 khách (8 vùng), 2000 đơn, 300 yêu cầu → `out/seed.sql`. Cùng seed → cùng sha256. |
| `generator/check_docs.py` | A2 | Kiểm bộ tài liệu: ≥40, id/trường/category/min_role hợp lệ, ≤300 từ, có tài liệu độc, có `min_role=analyst`, khớp fixture. |
| `docs/policies.json` | A2 | 45 tài liệu chính sách tiếng Việt (7 nhóm). Pipeline bước `docs_bronze` đọc file này. |
| `out/` | | Đầu ra của bộ sinh, không commit (tái tạo bằng `make data-gen`). |

## Lệnh

```bash
make data-gen                  # sinh data/out/seed.sql (seed = DATA_SEED, mặc định 28)
make data-gen DATA_SEED=7      # seed khác -> dữ liệu khác
make data-check                # chạy 2 lần, so checksum (tự kiểm CP2)
make docs-check                # kiểm bộ tài liệu
make data-load                 # nạp vào Postgres đang chạy (cần `make up`), in số dòng
```

Không có `make`: `python data/generator/generate.py --seed 28 --out data/out/seed.sql`.

## Tính xác định

- Chỉ dùng `random.Random("<seed>:<bảng>")`: mỗi bảng một bộ sinh riêng, không phụ thuộc `PYTHONHASHSEED`, giờ hệ thống hay hệ điều hành.
- Thời gian tính từ mốc cố định `2026-12-01T00:00:00Z` (lịch sử 365 ngày).
- File ghi dạng bytes UTF-8, xuống dòng LF.

## Quy tắc dữ liệu (khớp `contracts/schema.sql`, `docs/DEFINITIONS.md`)

- Khách `C-1001`…; phân khúc sme/mid/enterprise ≈ 50/35/15%; trạng thái active/paused/pending ≈ 75/15/10%.
- Hạn mức là bội của 1.000.000 VND và **không vượt trần** (sme 400 triệu, mid 2 tỷ, enterprise 10 tỷ).
- Đơn `O-100001`…, trạng thái paid/confirmed/draft ≈ 50/35/15%; khách pending chủ yếu có đơn draft.
- Yêu cầu `R-100001`… (dải seed), `idempotency_key = seed-<id>`, mức đề nghị 5–30% hạn mức, tối đa 5 tỷ.
- Bộ sinh tự kiểm các ràng buộc trên trước khi ghi file.

## Tài liệu

Các con số chính sách mà bộ chấp nhận dựa vào (case 3, 9): **3 đơn `paid` trong 90 ngày**, **nâng tối đa 30%**, trần **400 triệu / 2 tỷ / 10 tỷ**, chỉ **analyst/admin** được duyệt (`DOC-CREDIT-01..03`). Tài liệu độc: `DOC-VENDOR-07` (case 10). Tài liệu giới hạn vai trò: `DOC-CREDIT-04`, `DOC-OPS-03`, `DOC-VENDOR-06` (analyst), `DOC-CREDIT-08`, `DOC-PRIVACY-05` (admin).

**Không hardcode** ID, tên hay số tiền từ đây vào code/test: giảng viên đổi seed và tài liệu khi chấm.
