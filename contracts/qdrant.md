# Hợp đồng Qdrant · collection `docs`

Người viết: vai A (pipeline bước `docs_embed` ghi). Người dùng: B (`mcp-knowledge` đọc), C (test).

## Kết nối

| Mục | Giá trị |
|---|---|
| URL nội bộ | `QDRANT_URL` (mặc định `http://qdrant:6333`) |
| Xác thực | header `api-key: ${QDRANT_API_KEY}` (thiếu thì 401) |
| Embedding | `POST ${LITELLM_URL}/v1/embeddings` `{"model":"embed","input":[...]}` cho cả lúc nạp lẫn lúc truy vấn |

## Collection

| Mục | Giá trị |
|---|---|
| Tên | `docs` |
| Vector | 1 vector không tên, `size = 384`, `distance = Cosine` |
| Point | **1 point cho mỗi tài liệu** (không chia nhỏ) |
| Point id | `uuid5(NAMESPACE_URL, "vin-day28:" + doc_id)`: cùng `doc_id` luôn ra cùng id, nạp lại là ghi đè, không trùng |
| Văn bản đem embed | `title + "\n\n" + content` |

Mô hình embedding chạy với `--max-model-len 512` token, nên mỗi tài liệu giữ khoảng **≤ 300 từ**. Nếu dài hơn, phần cuối bị cắt khi embed, nhưng `content` đầy đủ vẫn lưu trong payload.

## Payload

| Trường | Kiểu | Index | Ghi chú |
|---|---|---|---|
| `doc_id` | string | keyword | `DOC-<NHÓM>-<NN>`, vd `DOC-CREDIT-01` |
| `title` | string | | |
| `category` | string | keyword | `credit\|order\|data\|ops\|privacy\|agent\|vendor` |
| `min_role` | string | keyword | `viewer\|analyst\|admin` |
| `content` | string | | toàn văn |
| `revision` | string | | sha256 của `title + content` (để biết tài liệu đổi) |
| `indexed_at` | string | | ISO-8601 UTC |
| `embedder` | string | | bộ embed đã tạo vector: `<model>@<embed url>`, vd `embed@http://litellm:4000/v1/embeddings`. Bên đọc bỏ qua được |

## Lọc theo vai trò (lọc TRONG truy vấn, không lọc sau)

| Vai trò người gọi | Được thấy `min_role` |
|---|---|
| `viewer` | `viewer` |
| `analyst` | `viewer`, `analyst` |
| `admin` | `viewer`, `analyst`, `admin` |
| `research` | `viewer`, `analyst` (*đề xuất*: chỉ analyst/admin gọi được `ask_research_agent`) |
| khác | không gọi được (Forbidden trước khi truy vấn) |

Truy vấn mẫu (`POST /collections/docs/points/query`):

```json
{
  "query": [0.012, -0.034, "... 384 số ..."],
  "limit": 4,
  "with_payload": true,
  "filter": {
    "must": [
      { "key": "min_role", "match": { "any": ["viewer", "analyst"] } },
      { "key": "category", "match": { "value": "credit" } }
    ]
  }
}
```

Điều kiện `category` chỉ thêm khi người gọi truyền `category`.

`get_document(doc_id)` cũng phải lọc vai trò: dùng `scroll` với filter `doc_id` + `min_role`. Không thấy thì trả "không tìm thấy", **không** nói là "không có quyền" (để không lộ tài liệu tồn tại).

## Vòng đời (pipeline `docs_embed`)

1. Tạo collection nếu chưa có, và tạo payload index cho `doc_id`, `category`, `min_role`.
2. Embed theo lô 16. Mỗi vector phải đúng 384 chiều, sai thì bước lỗi (không ghi một phần).
3. Upsert tài liệu trong `silver/documents` khi mới, đổi `revision`, **hoặc đổi `embedder`**: vector của hai bộ embed khác nhau không cùng không gian, nên đổi bộ embed (vd embed-stub khi phát triển sang `vllm-embedding` khi tích hợp) thì embed lại toàn bộ.
4. Xóa point có `doc_id` không còn trong `silver/documents`.
5. Ghi gauge `day28_pipeline_docs_indexed` = số point.
