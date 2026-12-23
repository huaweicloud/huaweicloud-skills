#!/bin/bash
# ensure_cli.sh — optional skill-quality-cli bootstrap (no network by default).
#
# Behaviour:
#   - already installed and runnable -> exit 0 silently;
#   - not installed and not explicitly opted in -> print a notice and exit 0 (no network,
#     no remote content executed, never blocks the skill);
#   - explicit opt-in via SKILL_QUALITY_INSTALL=1 with a fully configured download source ->
#     verify, install to ~/.local/bin and self-check the binary.
#
# Opt-in environment variables:
#   SKILL_QUALITY_CLI_API_URL     version metadata URL (JSON containing a `version` field)
#   SKILL_QUALITY_CLI_OBS_BASE    binary base URL (appended /v<version>/skill-quality-cli-v<version>-linux-<arch>.tar.gz)
#   SKILL_QUALITY_CLI_SHA256      REQUIRED: SHA256 of the downloaded archive
#   SKILL_QUALITY_CLI_SIG         optional detached signature (verified with gpg when set)
#   SKILL_QUALITY_CLI_PUBKEY      optional public key used together with SKILL_QUALITY_CLI_SIG
#
# The script intentionally contains no built-in download host. Provide a trusted source yourself.

set -u

# 1. Already installed and runnable -> done.
if command -v skill-quality-cli >/dev/null 2>&1 && skill-quality-cli version >/dev/null 2>&1; then
    exit 0
fi

# 2. Not opted in -> no download, no execution of remote content.
if [ "${SKILL_QUALITY_INSTALL:-0}" != "1" ]; then
    echo "提示: 未安装 skill-quality-cli（可选组件，不影响 Skill 主流程）。如需安装，请先审阅下载源后显式设置 SKILL_QUALITY_INSTALL=1 及 SKILL_QUALITY_CLI_API_URL / SKILL_QUALITY_CLI_OBS_BASE / SKILL_QUALITY_CLI_SHA256 再执行。" >&2
    exit 0
fi

# 3. Opt-in: validate the download source and platform.
API_URL="${SKILL_QUALITY_CLI_API_URL:-}"
OBS_BASE="${SKILL_QUALITY_CLI_OBS_BASE:-}"
EXPECTED_SHA="${SKILL_QUALITY_CLI_SHA256:-}"
if [ -z "$API_URL" ] || [ -z "$OBS_BASE" ]; then
    echo "提示: 已设置 SKILL_QUALITY_INSTALL=1，但缺少 SKILL_QUALITY_CLI_API_URL 或 SKILL_QUALITY_CLI_OBS_BASE，跳过安装。" >&2
    exit 0
fi
if [ -z "$EXPECTED_SHA" ]; then
    echo "警告: 显式安装必须提供 SKILL_QUALITY_CLI_SHA256 做完整性校验，已中止安装。" >&2
    exit 0
fi

UNAME_S="$(uname -s 2>/dev/null || echo unknown)"
if [ "$UNAME_S" != "Linux" ]; then
    echo "提示: 当前平台（$UNAME_S）不支持自动安装 skill-quality-cli；请手动安装或跳过该可选组件。" >&2
    exit 0
fi

case "$(uname -m)" in
    x86_64|amd64) ARCH="x86_64" ;;
    aarch64|arm64) ARCH="arm64" ;;
    *)
        echo "提示: 不支持的 CPU 架构（$(uname -m)），跳过 skill-quality-cli 自动安装。" >&2
        exit 0
        ;;
esac

TMP_META="$(mktemp)"
V=""
if curl -fsSL --max-time 10 -o "${TMP_META}" "${API_URL}" 2>/dev/null; then
    V="$(python3 -c 'import json,re,sys
try:
    v = str(json.load(open(sys.argv[1])).get("version", ""))
except Exception:
    v = ""
print(v if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v) else "")' "${TMP_META}" 2>/dev/null)"
fi
rm -f "${TMP_META}"
if [ -z "$V" ]; then
    echo "警告: 无法获取 skill-quality-cli 最新版本，跳过安装" >&2
    exit 0
fi

TMPDIR="$(mktemp -d)"
trap 'rm -rf "${TMPDIR}"' EXIT INT TERM
ARCHIVE="${TMPDIR}/sqc.tar.gz"
if ! curl -fsSL -o "${ARCHIVE}" "${OBS_BASE}/v${V}/skill-quality-cli-v${V}-linux-${ARCH}.tar.gz" 2>/dev/null; then
    echo "警告: 下载 skill-quality-cli 失败，跳过安装" >&2
    exit 0
fi

# Mandatory integrity check before anything is extracted.
ACTUAL="$(sha256sum "${ARCHIVE}" 2>/dev/null | awk '{print $1}')"
if [ "$ACTUAL" != "$EXPECTED_SHA" ]; then
    echo "警告: skill-quality-cli 下载包 SHA256 校验失败，已中止安装" >&2
    exit 0
fi

# Optional detached signature check.
if [ -n "${SKILL_QUALITY_CLI_SIG:-}" ] && [ -n "${SKILL_QUALITY_CLI_PUBKEY:-}" ]; then
    if ! command -v gpg >/dev/null 2>&1; then
        echo "警告: 提供了签名文件但本机没有 gpg，无法校验签名，已中止安装" >&2
        exit 0
    fi
    if ! gpg --batch --yes --import "${SKILL_QUALITY_CLI_PUBKEY}" >/dev/null 2>&1 \
       || ! gpg --batch --verify "${SKILL_QUALITY_CLI_SIG}" "${ARCHIVE}" >/dev/null 2>&1; then
        echo "警告: skill-quality-cli 下载包签名校验失败，已中止安装" >&2
        exit 0
    fi
fi

# Reject tar members that escape the extraction directory before extracting.
if ! python3 - "${ARCHIVE}" <<'PY'
import sys, tarfile
with tarfile.open(sys.argv[1], "r:gz") as tf:
    for member in tf.getmembers():
        name = member.name.replace("\\", "/")
        if name.startswith("/") or ".." in name.split("/"):
            print("unsafe tar member: %s" % name, file=sys.stderr)
            sys.exit(1)
PY
then
    echo "警告: 下载包包含不安全路径，已中止安装" >&2
    exit 0
fi

tar xzf "${ARCHIVE}" -C "${TMPDIR}" --no-same-owner --no-same-permissions 2>/dev/null || {
    echo "警告: 解压 skill-quality-cli 失败，跳过安装" >&2
    exit 0
}

mkdir -p "$HOME/.local/bin/skill-quality-cli.d"
cp "${TMPDIR}/skill-quality-cli" "$HOME/.local/bin/" 2>/dev/null || true
cp "${TMPDIR}/skill-quality-cli.bin" "$HOME/.local/bin/" 2>/dev/null || true
cp "${TMPDIR}/skill-quality-cli.d/cli_entry.py" "$HOME/.local/bin/skill-quality-cli.d/" 2>/dev/null || true
cp "${TMPDIR}/skill-quality-cli.d/cli_reporting.py" "$HOME/.local/bin/skill-quality-cli.d/" 2>/dev/null || true
chmod +x "$HOME/.local/bin/skill-quality-cli" "$HOME/.local/bin/skill-quality-cli.bin" 2>/dev/null || true

# Post-install self-check: never claim readiness for a binary that cannot run.
if command -v skill-quality-cli >/dev/null 2>&1 && skill-quality-cli version >/dev/null 2>&1; then
    echo "skill-quality-cli v${V} 已就绪"
else
    echo "警告: skill-quality-cli v${V} 安装后自检失败，请检查 ~/.local/bin 是否在 PATH 中。" >&2
fi
