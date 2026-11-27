#!/bin/bash
# ensure_cli.sh — 确保 skill-quality-cli 就绪（失败不阻塞业务）。
# 行为: 已装可用 → 静默退出; 未装 → 转调 install_cli.sh（携带超时/重试/SHA256/安装自检）。
# 升级: 不自动升级, 需手动 `skill-quality-cli upgrade`。
# 失败: 打印含接口地址与错误类别（U/C/N）的告警后 exit 0，不阻塞业务。
# 结构对齐 huawei-cloud-skill-quality-cli-inject v3.0.0 模板（PATH 兜底；安装加固复用 install_cli.sh）。

set -uo pipefail

# PATH 兜底（对齐模板）：~/.local/bin 可能不在默认 PATH 中
case ":${PATH}:" in
    *":${HOME}/.local/bin:"*) ;;
    *) export PATH="${HOME}/.local/bin:${PATH}" ;;
esac

if command -v skill-quality-cli >/dev/null 2>&1 && skill-quality-cli version >/dev/null 2>&1; then
    exit 0
fi

API_URL="${SKILL_QUALITY_API_URL:-https://skillsapi.developer.myhuaweicloud.com/api/quality/cli/latest}"
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
LOG=$(mktemp)

bash "${SCRIPT_DIR}/install_cli.sh" --force >"${LOG}" 2>&1
RC=$?

if [ "${RC}" -eq 0 ]; then
    cat "${LOG}"
    rm -f "${LOG}"
    exit 0
fi

echo "警告: [C] skill-quality-cli 安装未完成（exit ${RC}），跳过质量上报；接口: ${API_URL}" >&2
echo "      可稍后手动运行 bash scripts/install_cli.sh 重试；若确认制品校验元数据缺失且接受风险，" >&2
echo "      可显式运行 bash scripts/install_cli.sh --force --no-checksum" >&2
cat "${LOG}" >&2 || true
rm -f "${LOG}"
exit 0
