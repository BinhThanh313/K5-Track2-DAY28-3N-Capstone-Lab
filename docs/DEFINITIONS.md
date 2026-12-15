# Định nghĩa chỉ số (nhóm chọn, áp dụng nhất quán cho Gold, `serving.account_features` và câu trả lời của agent)

| Chỉ số | Định nghĩa |
|---|---|
| `confirmed_order_count` | Số đơn của khách có `status IN ('confirmed', 'paid')`. Đơn `paid` là đơn đã xác nhận rồi thanh toán, nên vẫn tính là đã xác nhận. Đơn `draft` không tính. |
| `confirmed_total_vnd` | Tổng `amount_vnd` của các đơn trên (VND, số nguyên). Khách không có đơn nào thì bằng `0`, không phải `NULL`. |
| `open_request_count` | Số yêu cầu nâng hạn mức của khách có `status = 'submitted'`. |
| `credit_vnd` | Hạn mức hiện tại trong CRM (Silver mới nhất). |
| `gold_version` | Version Delta của bảng `gold/account_facts` **đã được công bố** (ghi trong `manifests/latest.json`). Phiên bản Delta đã ghi mà chưa công bố (vd. bị contract chặn) thì không tính. |
| `region_summary` | Gom theo `region`: số khách, số khách `active`, tổng `credit_vnd`, tổng `confirmed_order_count`, tổng `confirmed_total_vnd`, tổng `open_request_count`. |
| Trần hạn mức theo phân khúc | `sme` 400.000.000 · `mid` 2.000.000.000 · `enterprise` 10.000.000.000 VND. Kiểm trong data contract, không kiểm bằng CHECK của Postgres. |

Kiểm chứng độc lập (SQL trên Silver, dùng trong bộ test):

```sql
SELECT a.id,
       count(o.id) FILTER (WHERE o.status IN ('confirmed','paid'))                         AS confirmed_order_count,
       coalesce(sum(o.amount_vnd) FILTER (WHERE o.status IN ('confirmed','paid')), 0)      AS confirmed_total_vnd
FROM silver_accounts a
LEFT JOIN silver_orders o ON o.account_id = a.id
GROUP BY a.id;
```
