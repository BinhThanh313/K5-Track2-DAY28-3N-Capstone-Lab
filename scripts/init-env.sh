#!/usr/bin/env bash
# Chủ sở hữu: B. Sinh .env từ .env.example: điền giá trị ngẫu nhiên cho mọi biến đang trống.
# - Idempotent: biến đã có giá trị trong .env thì giữ nguyên; biến mới thêm vào .env.example thì được bổ sung.
# - Bỏ comment cuối dòng (`TEN=   # ghi chú`) trước khi xét giá trị.
# - Không bao giờ in bí mật ra màn hình. Quyền 600 (trên Windows/NTFS chmod không có tác dụng).
set -euo pipefail
cd "$(dirname "$0")/.."

EXAMPLE=.env.example
TARGET=.env

rand_hex() {  # $1 = số byte
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex "$1"
  else python3 -c "import secrets,sys; print(secrets.token_hex(int(sys.argv[1])))" "$1"; fi
}

gen_value() {  # sinh giá trị theo tên biến
  case "$1" in
    LANGFUSE_ENCRYPTION_KEY) rand_hex 32 ;;                    # Langfuse yêu cầu đúng 64 ký tự hex
    LANGFUSE_PUBLIC_KEY)     echo "pk-lf-$(rand_hex 16)" ;;
    LANGFUSE_SECRET_KEY)     echo "sk-lf-$(rand_hex 16)" ;;
    LITELLM_MASTER_KEY|*_LITELLM_KEY) echo "sk-$(rand_hex 16)" ;;  # LiteLLM yêu cầu tiền tố sk-
    *)                       rand_hex 16 ;;                     # 32 ký tự hex, an toàn trong URL
  esac
}

touch "$TARGET"
chmod 600 "$TARGET" 2>/dev/null || true

added=0
while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%$'\r'}"
  [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]] || continue
  name="${BASH_REMATCH[1]}"
  value="$(sed -E 's/[[:space:]]+#.*$//; s/^[[:space:]]+//; s/[[:space:]]+$//' <<<"${BASH_REMATCH[2]}")"
  [[ "$value" == \#* ]] && value=""
  if grep -qE "^${name}=[^[:space:]#]" "$TARGET"; then continue; fi    # đã có giá trị
  sed -i.bak "/^${name}=/d" "$TARGET" && rm -f "$TARGET.bak"           # bỏ dòng rỗng cũ nếu có
  [[ -z "$value" ]] && value="$(gen_value "$name")"
  printf '%s=%s\n' "$name" "$value" >> "$TARGET"
  added=$((added + 1))
done < "$EXAMPLE"
echo "[init-env] .env: thêm $added biến"

if [[ ! -f .llm.env ]]; then
  cp .llm.env.example .llm.env
  chmod 600 .llm.env 2>/dev/null || true
  echo "[init-env] đã tạo .llm.env từ mẫu: hãy điền LLM_API_KEY (model đổi bằng LLM_MODEL trong .env)"
elif ! grep -qE '^LLM_API_KEY=[^[:space:]#]' .llm.env; then
  echo "[init-env] CẢNH BÁO: .llm.env chưa có LLM_API_KEY (alias llm sẽ không trả lời)"
fi
