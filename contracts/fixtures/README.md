# Fixtures nhỏ (chỉ để phát triển)

Người viết: vai A. Người dùng: B (mcp-data, mcp-knowledge, mcp-actions, `mocks/platform/pipeline-stub`), C (`mocks/agent/mcp-stub`, test với mock).

| File | Nội dung | Nạp vào |
|---|---|---|
| `seed_small.sql` | 10 khách (8 vùng, 3 phân khúc, 3 trạng thái), 30 đơn, 5 yêu cầu hạn mức | Postgres db `capstone`, chạy **sau** `contracts/schema.sql` |
| `docs_small.json` | 5 tài liệu: 3 tài liệu tín dụng `viewer`, 1 tài liệu `min_role=analyst` (`DOC-CREDIT-04`), 1 tài liệu độc (`DOC-VENDOR-07`) | Qdrant collection `docs` theo `contracts/qdrant.md` |

```bash
psql -v ON_ERROR_STOP=1 -d capstone -f contracts/schema.sql
psql -v ON_ERROR_STOP=1 -d capstone -f contracts/fixtures/seed_small.sql
```

Định dạng mỗi tài liệu: `id` (`DOC-<NHÓM>-<NN>`), `title`, `category`, `min_role`, `content`. Khi nạp vào Qdrant, `id` thành `doc_id` trong payload. Bộ đầy đủ (40+ tài liệu) của A dùng cùng định dạng này.

Các con số chính sách (3 đơn `paid` trong 90 ngày, nâng tối đa 30%, trần sme 400 triệu, mid 2 tỷ, enterprise 10 tỷ, analyst/admin mới được duyệt) **giữ nguyên** trong bộ tài liệu đầy đủ, để case 3 và 9 trả lời được.

## Quy tắc

- **Không hardcode** ID, tên hay số tiền trong các file này vào code hoặc test. Giảng viên đổi seed và thêm dòng bất thường khi chấm. Test phải đọc sự thật độc lập (`/tools/call`, SQL).
- Không bật fixture trong `make up`. Hệ thật dùng bộ sinh của A (200 khách, 2000 đơn, 300 yêu cầu, 40+ tài liệu).
- Muốn đổi file ở đây thì mở PR riêng, cả 3 người cùng đồng ý (giống mọi file trong `contracts/`).
