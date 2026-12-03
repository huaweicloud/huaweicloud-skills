#!/usr/bin/env bash
# 按需询价（尽力而为）。注意：新版 KooCLI 已移除 BSS 询价 Action，可能不可用。
# 用法: ./query-pricing.sh <region> <flavor_code> [count]
set -euo pipefail
REGION="${1:-}"; FLAVOR="${2:-}"; COUNT="${3:-1}"
if [ -z "$REGION" ] || [ -z "$FLAVOR" ]; then
  echo "用法: $0 <region> <flavor_code> [count]" >&2
  exit 2
fi
echo "[info] 尝试用 BSS 询价：region=$REGION flavor=$FLAVOR count=$COUNT"
if hcloud BSS ListOnDemandResourceRatings --help >/dev/null 2>&1; then
  hcloud BSS ListOnDemandResourceRatings --cli-region="$REGION" \
    --product_infos.1.id="$FLAVOR" --product_infos.1.region="$REGION" \
    --product_infos.1.quantity="$COUNT" --cli-output=json 2>&1 || true
else
  cat >&2 <<'MSG'
[WARN] 当前 KooCLI 不支持 BSS 询价接口（新版已移除），无法自动询价。
        请改用：① 会计中心/价格计算器按规格与用量估算；
                ② API Explorer 调用 BSS 按需询价接口（需 bss:bill:view 权限）；
                ③ 规格见 `infer_api.py call list_infer_cluster_flavors --query type=MANAGED` 返回的 billing.code。
        注意：不要编造价格；以控制台为准。创建/扩容后可用 stop_infer_service 止损。
MSG
  exit 3
fi
