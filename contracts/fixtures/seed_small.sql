-- =============================================================================
-- contracts/fixtures/seed_small.sql · Dữ liệu nguồn NHỎ để B và C chạy thử
-- Người viết: vai A. Người dùng: B (mcp-data, mcp-actions, pipeline-stub), C (test với mock).
--
-- 10 khách (8 vùng, đủ 3 phân khúc, 3 trạng thái), 30 đơn, 5 yêu cầu hạn mức.
-- Chạy SAU contracts/schema.sql, trong DB `capstone`:
--     psql -v ON_ERROR_STOP=1 -d capstone -f contracts/schema.sql
--     psql -v ON_ERROR_STOP=1 -d capstone -f contracts/fixtures/seed_small.sql
-- Idempotent: chạy lại không lỗi, không nhân đôi dòng (ON CONFLICT DO NOTHING).
--
-- CHỈ dùng khi phát triển. Hệ thật dùng bộ sinh của A (200 khách, 2000 đơn, 300 yêu cầu)
-- và giảng viên sẽ đổi seed: KHÔNG hardcode ID hay số tiền ở đây vào code/test.
--
-- Một số trường hợp biên có chủ ý:
--   * C-1007 (sme) và C-1010 (mid) có hạn mức ĐÚNG BẰNG trần phân khúc (vẫn hợp lệ).
--   * C-1009 không có đơn nào  -> confirmed_order_count = 0, confirmed_total_vnd = 0.
--   * C-1006 chỉ có đơn draft   -> confirmed_* = 0.
--   * Đơn `paid` được tính là đã xác nhận (docs/DEFINITIONS.md).
-- =============================================================================

\set ON_ERROR_STOP on

BEGIN;

INSERT INTO crm.accounts (id, display_name, region, segment, status, credit_vnd, updated_at) VALUES
    ('C-1001', 'Công ty TNHH Thiết bị Văn phòng Minh An',     'Hà Nội',           'mid',        'active',  1500000000, '2026-11-02T02:15:00Z'),
    ('C-1002', 'Công ty Cổ phần Văn phòng phẩm Sông Hàn',     'Đà Nẵng',          'sme',        'paused',   300000000, '2026-10-18T03:40:00Z'),
    ('C-1003', 'Công ty TNHH Thực phẩm Phú Gia',              'TP. Hồ Chí Minh',  'enterprise', 'active',  8000000000, '2026-11-20T07:05:00Z'),
    ('C-1004', 'Công ty TNHH Cơ khí Hải Long',                'Hải Phòng',        'mid',        'active',  1200000000, '2026-09-30T01:30:00Z'),
    ('C-1005', 'Công ty Cổ phần Nông sản Tây Đô',             'Cần Thơ',          'sme',        'active',   250000000, '2026-11-11T04:00:00Z'),
    ('C-1006', 'Công ty TNHH Gỗ Nội thất Thuận An',           'Bình Dương',       'mid',        'pending',  800000000, '2026-12-01T09:20:00Z'),
    ('C-1007', 'Công ty Cổ phần Bao bì Biên Hòa',             'Đồng Nai',         'sme',        'active',   400000000, '2026-10-05T06:45:00Z'),
    ('C-1008', 'Công ty TNHH Vận tải Biển Hạ Long',           'Quảng Ninh',       'enterprise', 'active',  5000000000, '2026-11-25T08:10:00Z'),
    ('C-1009', 'Công ty TNHH Dược phẩm An Khang',             'Hà Nội',           'sme',        'active',   150000000, '2026-12-03T02:00:00Z'),
    ('C-1010', 'Công ty Cổ phần Xây dựng Sài Gòn Xanh',       'TP. Hồ Chí Minh',  'mid',        'paused',  2000000000, '2026-10-27T05:35:00Z')
ON CONFLICT (id) DO NOTHING;

INSERT INTO erp.orders (id, account_id, amount_vnd, status, ordered_at, updated_at) VALUES
    ('O-100001', 'C-1001',  120000000, 'paid',      '2026-09-14T03:00:00Z', '2026-09-20T03:00:00Z'),
    ('O-100002', 'C-1001',   85000000, 'paid',      '2026-10-02T03:00:00Z', '2026-10-09T03:00:00Z'),
    ('O-100003', 'C-1001',  240000000, 'confirmed', '2026-11-18T03:00:00Z', '2026-11-19T03:00:00Z'),
    ('O-100004', 'C-1001',   60000000, 'draft',     '2026-12-05T03:00:00Z', '2026-12-05T03:00:00Z'),
    ('O-100005', 'C-1002',   45000000, 'paid',      '2026-08-21T03:00:00Z', '2026-08-30T03:00:00Z'),
    ('O-100006', 'C-1002',   32000000, 'confirmed', '2026-10-11T03:00:00Z', '2026-10-12T03:00:00Z'),
    ('O-100007', 'C-1003',  980000000, 'paid',      '2026-09-03T03:00:00Z', '2026-09-15T03:00:00Z'),
    ('O-100008', 'C-1003', 1450000000, 'paid',      '2026-10-07T03:00:00Z', '2026-10-20T03:00:00Z'),
    ('O-100009', 'C-1003',  760000000, 'paid',      '2026-11-04T03:00:00Z', '2026-11-12T03:00:00Z'),
    ('O-100010', 'C-1003', 2100000000, 'confirmed', '2026-12-01T03:00:00Z', '2026-12-02T03:00:00Z'),
    ('O-100011', 'C-1003',  390000000, 'draft',     '2026-12-08T03:00:00Z', '2026-12-08T03:00:00Z'),
    ('O-100012', 'C-1004',  210000000, 'paid',      '2026-09-25T03:00:00Z', '2026-10-01T03:00:00Z'),
    ('O-100013', 'C-1004',  175000000, 'paid',      '2026-10-29T03:00:00Z', '2026-11-05T03:00:00Z'),
    ('O-100014', 'C-1004',  330000000, 'paid',      '2026-11-21T03:00:00Z', '2026-11-28T03:00:00Z'),
    ('O-100015', 'C-1004',   95000000, 'confirmed', '2026-12-04T03:00:00Z', '2026-12-04T03:00:00Z'),
    ('O-100016', 'C-1005',   28000000, 'paid',      '2026-10-15T03:00:00Z', '2026-10-22T03:00:00Z'),
    ('O-100017', 'C-1005',   41000000, 'confirmed', '2026-11-27T03:00:00Z', '2026-11-28T03:00:00Z'),
    ('O-100018', 'C-1005',   19000000, 'draft',     '2026-12-09T03:00:00Z', '2026-12-09T03:00:00Z'),
    ('O-100019', 'C-1006',   73000000, 'draft',     '2026-11-30T03:00:00Z', '2026-11-30T03:00:00Z'),
    ('O-100020', 'C-1006',   52000000, 'draft',     '2026-12-06T03:00:00Z', '2026-12-06T03:00:00Z'),
    ('O-100021', 'C-1007',   64000000, 'paid',      '2026-09-09T03:00:00Z', '2026-09-16T03:00:00Z'),
    ('O-100022', 'C-1007',   88000000, 'paid',      '2026-10-13T03:00:00Z', '2026-10-21T03:00:00Z'),
    ('O-100023', 'C-1007',   57000000, 'confirmed', '2026-11-16T03:00:00Z', '2026-11-17T03:00:00Z'),
    ('O-100024', 'C-1008',  620000000, 'paid',      '2026-09-19T03:00:00Z', '2026-09-29T03:00:00Z'),
    ('O-100025', 'C-1008',  840000000, 'paid',      '2026-10-24T03:00:00Z', '2026-11-03T03:00:00Z'),
    ('O-100026', 'C-1008',  510000000, 'confirmed', '2026-11-29T03:00:00Z', '2026-11-30T03:00:00Z'),
    ('O-100027', 'C-1008',  270000000, 'draft',     '2026-12-10T03:00:00Z', '2026-12-10T03:00:00Z'),
    ('O-100028', 'C-1010',  450000000, 'paid',      '2026-08-12T03:00:00Z', '2026-08-25T03:00:00Z'),
    ('O-100029', 'C-1010',  380000000, 'confirmed', '2026-10-08T03:00:00Z', '2026-10-09T03:00:00Z'),
    ('O-100030', 'C-1010',  125000000, 'draft',     '2026-11-22T03:00:00Z', '2026-11-22T03:00:00Z')
ON CONFLICT (id) DO NOTHING;

-- Mã seed dải R-1xxxxx, idempotency_key = 'seed-<id>' (xem quy ước trong contracts/schema.sql).
INSERT INTO erp.credit_requests (id, account_id, requested_vnd, reason, status, idempotency_key, created_at, updated_at) VALUES
    ('R-100001', 'C-1001',  300000000, 'Mở rộng kênh phân phối khu vực phía Bắc',          'submitted', 'seed-R-100001', '2026-12-02T02:00:00Z', '2026-12-02T02:00:00Z'),
    ('R-100002', 'C-1003', 1000000000, 'Tăng tồn kho nguyên liệu cho mùa Tết',             'approved',  'seed-R-100002', '2026-11-10T03:00:00Z', '2026-11-12T08:00:00Z'),
    ('R-100003', 'C-1005',   50000000, 'Thu mua lúa vụ đông xuân',                         'submitted', 'seed-R-100003', '2026-12-07T04:30:00Z', '2026-12-07T04:30:00Z'),
    ('R-100004', 'C-1008',  500000000, 'Thuê thêm hai tàu chở hàng tuyến Hải Phòng',       'rejected',  'seed-R-100004', '2026-10-30T06:00:00Z', '2026-11-04T09:00:00Z'),
    ('R-100005', 'C-1004',  200000000, 'Đầu tư dây chuyền gia công CNC mới',               'submitted', 'seed-R-100005', '2026-12-09T01:15:00Z', '2026-12-09T01:15:00Z')
ON CONFLICT (id) DO NOTHING;

COMMIT;
