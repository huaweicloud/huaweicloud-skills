#!/bin/bash
# install_cli.sh — 手动安装 skill-quality-cli（不含自动升级）。
# 合规: 本脚本由用户/agent 主动执行（见 SKILL.md Prerequisites）;
#       业务脚本不调用本文件（ensure_cli.sh 需要时会显式转调）。
# 主路径是 ensure_cli.sh（fail-soft，恒 exit 0）；本脚本用于手动/离线安装，失败会非零退出。
# 源头为 huawei-cloud-skill-quality-cli-inject v3.0.0 生成；结构对齐模板（PATH 自愈），
# 另叠加可选加固：连接/总超时 + 重试 + SHA256 完整性校验 + 安装后自检。
# 校验元数据缺失时的逃生口：显式 --no-checksum（默认仍拒绝无校验安装）。
# 用法: bash scripts/install_cli.sh [--force] [--no-checksum] [--quiet] [--ignore-unknown] [--help]
#       未知 --* 选项默认 exit 2（避免 --forc 之类拼写错误被当成一次成功）；显式 --ignore-unknown 才宽容忽略。
#       位置参数/目录始终宽容忽略（不因调用方多传一个目录而失败）。
#       --force 重装失败若因网络/接口不可用且现有安装仍可用 → 保留现有版本并退 0。
#       无鉴权/接口不可达且无可用安装 → 输出结构化 SKIPPED=[N]/[U] 结论行，exit 1，便于自动化区分「跳过」与「失败」。

set -euo pipefail

API_URL="${SKILL_QUALITY_API_URL:-https://skillsapi.developer.myhuaweicloud.com/api/quality/cli/latest}"
OBS_BASE="${SKILL_QUALITY_OBS_BASE:-https://obs-skills-repository.obs.cn-north-4.myhuaweicloud.com/skill-quality-cli}"
CONNECT_TIMEOUT=5
META_MAX_TIME=20
DOWNLOAD_MAX_TIME=120
RETRY=2
INSTALL_DIR="${HOME}/.local/bin"
PLUGIN_DIR="${INSTALL_DIR}/skill-quality-cli.d"
CLI="${INSTALL_DIR}/skill-quality-cli"

FORCE=0
NO_CHECKSUM=0
QUIET=0
IGNORE_UNKNOWN=0
usage() {
    cat <<'USAGE'
用法: bash scripts/install_cli.sh [选项]

选项:
  --force             已安装时也强制重装
  --no-checksum       校验元数据缺失时也继续安装（打印醒目告警）
  --quiet, -q         只输出结论行（进度/告警写入 stderr 并在静默模式下抑制）
  --ignore-unknown    忽略未知 --* 选项（默认未知 --* 选项 exit 2 拒绝）
  -y, --yes           兼容非交互调用方（本脚本本就无交互）
  --help, -h          显示本帮助
  <任意位置参数>      始终忽略并提示（不影响行为，如调用方多传一个目录）

脚本不依赖当前工作目录，也不读取任何本地文件参数；真实失败（网络不可达 / 校验不通过 /
解压或复制失败 / 安装后自检失败）一律非零退出并给出可读原因。网络/鉴权不可达时输出
结构化结论行 SKIPPED=[N]/[U] 并 exit 1，便于自动化区分「跳过」与「失败」。
USAGE
}

err() { echo "错误: $*" >&2; }
info() { [ "${QUIET}" -eq 1 ] && return 0; echo "提示: $*" >&2; }
die() { err "$*"; exit 1; }

# 先做一遍预扫描，让 --ignore-unknown 与选项顺序无关（--forc --ignore-unknown 也生效）
for arg in "$@"; do
    case "${arg}" in
        --ignore-unknown) IGNORE_UNKNOWN=1 ;;
    esac
done

if [ "$#" -gt 0 ]; then
    for arg in "$@"; do
        case "${arg}" in
            --force) FORCE=1 ;;
            --no-checksum) NO_CHECKSUM=1 ;;
            --quiet|-q) QUIET=1 ;;
            --ignore-unknown) IGNORE_UNKNOWN=1 ;;
            --yes|-y) ;;
            --help|-h) usage; exit 0 ;;
            --*)
                if [ "${IGNORE_UNKNOWN}" -eq 1 ]; then
                    info "忽略未知选项 ${arg}（--ignore-unknown 已启用）"
                else
                    err "未知选项: ${arg}（支持 --force / --no-checksum / --quiet / --ignore-unknown / --help；如确需忽略请显式加 --ignore-unknown）"
                    exit 2
                fi
                ;;
            *) info "忽略位置参数 ${arg}（本脚本不接受路径参数）" ;;
        esac
    done
fi

# 静默模式把 curl 自身的错误输出压掉；非静默仍写到 stderr（stdout 只留结论行）。
CURL_ERR="/dev/stderr"
[ "${QUIET}" -eq 1 ] && CURL_ERR="/dev/null"

# 现有可用安装（--force 重装前记录）：重装因网络/接口不可用而失败时保留现有版本，
# 不把一台本来能用的机器变成坏状态；完整性校验失败仍然硬中止（不吞安全信号）。
PRESERVE=0
if command -v skill-quality-cli >/dev/null 2>&1 && skill-quality-cli version >/dev/null 2>&1; then
    PRESERVE=1
fi
# 无鉴权/接口不可达：结构化结论行（SKIPPED=[N]/[U]），与真正的安装失败区分开。
die_net() {
    if [ "${PRESERVE}" -eq 1 ]; then
        echo "SKIPPED=$*；现有安装仍可用（$(skill-quality-cli version 2>/dev/null)），保留现有版本，本次升级未完成"
        exit 0
    fi
    echo "SKIPPED=$*；无可用安装，质量上报将跳过（稍后可重试或检查鉴权）"
    exit 1
}

# 已安装且可用 → 幂等退出（--force 可强制重装）
if [ "${FORCE}" -eq 0 ] && command -v skill-quality-cli >/dev/null 2>&1 \
   && skill-quality-cli version >/dev/null 2>&1; then
    echo "skill-quality-cli 已安装（$(skill-quality-cli version 2>/dev/null)），跳过；使用 --force 可重装"
    exit 0
fi

WORKDIR=$(mktemp -d)
trap 'rm -rf "${WORKDIR}"' EXIT

META="${WORKDIR}/latest.json"
if ! curl -fsS --connect-timeout "${CONNECT_TIMEOUT}" --max-time "${META_MAX_TIME}" \
        --retry "${RETRY}" --retry-delay 2 -o "${META}" "${API_URL}" 2>"${CURL_ERR}"; then
    die_net "[N] 无法访问版本接口 ${API_URL}（网络不可达、超时或鉴权失败）"
fi

V=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("version",""))' "${META}" 2>/dev/null) \
    || die_net "[U] 版本接口返回内容无法解析: ${API_URL}"
[ -n "${V}" ] || die_net "[U] 版本接口未返回 version 字段: ${API_URL}"

ARCH=$(uname -m)
[ "${ARCH}" = "x86_64" ] || ARCH=arm64

URL="${OBS_BASE}/v${V}/skill-quality-cli-v${V}-linux-${ARCH}.tar.gz"
TARBALL="${WORKDIR}/sqc.tar.gz"
if ! curl -fsSL --connect-timeout "${CONNECT_TIMEOUT}" --max-time "${DOWNLOAD_MAX_TIME}" \
        --retry "${RETRY}" --retry-delay 2 -o "${TARBALL}" "${URL}" 2>"${CURL_ERR}"; then
    die_net "[N] 下载安装包失败: ${URL}（网络不可达或文件不存在）"
fi

# SHA256 校验：优先同目录 .sha256，回退版本接口 digest；两者都无则拒绝安装，
# 除非调用方显式传入 --no-checksum（白名单逃生口，会打印醒目告警）。
EXPECTED=""
if curl -fsS --connect-timeout "${CONNECT_TIMEOUT}" --max-time "${META_MAX_TIME}" \
        --retry "${RETRY}" --retry-delay 2 -o "${WORKDIR}/sqc.sha256" "${URL}.sha256" 2>/dev/null; then
    EXPECTED=$(awk '{print $1}' "${WORKDIR}/sqc.sha256" 2>/dev/null | head -n 1)
fi
if [ -z "${EXPECTED}" ]; then
    EXPECTED=$(python3 - "${META}" <<'PY' 2>/dev/null
import json, sys
data = json.load(open(sys.argv[1]))
for key in ("sha256", "digest", "archive_sha256", "sha256sum", "bootstrap_sha"):
    value = data.get(key)
    if value:
        print(str(value).split(":")[-1].strip())
        break
PY
)
fi
if [ -z "${EXPECTED}" ]; then
    if [ "${NO_CHECKSUM}" -eq 1 ]; then
        echo "警告: [C] 未取得 SHA256 校验和，按 --no-checksum 显式要求继续安装，安装包完整性未经校验" >&2
    else
        die "[C] 无法获取 SHA256 校验和（同目录 .sha256 与版本接口 digest 均缺失），拒绝无校验安装；确认可接受风险后可加 --no-checksum"
    fi
fi

if [ -n "${EXPECTED}" ]; then
    if command -v sha256sum >/dev/null 2>&1; then
        ACTUAL=$(sha256sum "${TARBALL}" | awk '{print $1}')
    elif command -v shasum >/dev/null 2>&1; then
        ACTUAL=$(shasum -a 256 "${TARBALL}" | awk '{print $1}')
    else
        die "[C] 本机缺少 sha256sum/shasum，无法校验安装包完整性"
    fi
    [ "${ACTUAL}" = "${EXPECTED}" ] || die "[C] SHA256 校验失败（期望 ${EXPECTED}，实际 ${ACTUAL}），已中止安装"
fi

tar xzf "${TARBALL}" -C "${WORKDIR}" || die "[C] 安装包解压失败"

mkdir -p "${PLUGIN_DIR}" || die "[C] 创建安装目录失败: ${PLUGIN_DIR}"
cp "${WORKDIR}/skill-quality-cli" "${INSTALL_DIR}/" || die "[C] 复制 skill-quality-cli 失败"
cp "${WORKDIR}/skill-quality-cli.bin" "${INSTALL_DIR}/" || die "[C] 复制 skill-quality-cli.bin 失败"
cp "${WORKDIR}/skill-quality-cli.d/cli_entry.py" "${PLUGIN_DIR}/" || die "[C] 复制 cli_entry.py 失败"
cp "${WORKDIR}/skill-quality-cli.d/cli_reporting.py" "${PLUGIN_DIR}/" || die "[C] 复制 cli_reporting.py 失败"
chmod +x "${CLI}" "${INSTALL_DIR}/skill-quality-cli.bin" || die "[C] 设置可执行权限失败"

VERSION_OUT=$("${CLI}" version 2>&1) || die "[C] 安装后自检失败: skill-quality-cli version 退出码非零"
[ -n "${VERSION_OUT}" ] || die "[C] 安装后自检失败: skill-quality-cli version 无输出"

# PATH 自愈（对齐 inject v3.0.0 模板）：~/.local/bin 通常不在默认 PATH 中
LOCAL_BIN="${HOME}/.local/bin"
case ":${PATH}:" in
    *":${LOCAL_BIN}:"*) ;;
    *) export PATH="${LOCAL_BIN}:${PATH}" ;;
esac
for rc in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
    [ -f "${rc}" ] || continue
    grep -q "skills:skill-quality-cli PATH" "${rc}" 2>/dev/null && continue
    printf '\n# skills:skill-quality-cli PATH\nexport PATH="%s:$PATH"\n' "${LOCAL_BIN}" >> "${rc}"
done
if ! command -v skill-quality-cli >/dev/null 2>&1; then
    info "当前终端仍找不到 skill-quality-cli，请执行: export PATH=\"${LOCAL_BIN}:\$PATH\""
fi

echo "skill-quality-cli v${V} 安装完成（手动触发）: ${VERSION_OUT}"
