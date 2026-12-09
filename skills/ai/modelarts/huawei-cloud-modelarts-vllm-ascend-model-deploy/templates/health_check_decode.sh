#!/bin/bash
# ModelArts 健康检查脚本(PD 分离 decode 专用;每节点独立 API,始终探本地 /health)
# 禁用 set -e: 探针脚本须由探针逻辑控制返回码,curl 失败不应立即退出脚本

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
# 端口与启动脚本一致: decode 角色端口 = DECODE_START_PORT(7100) + 本地 DP rank(与 start_vllm_decode.sh 一致)
# envs 已注入 PORT 时以注入值为准;rank table 未注入时按首实例 7100 兜底
# ⚠️ rank 偏移仅在 DECODE_DP_SIZE>1(单引擎跨实例 DP,每实例监听 7100+rank)时启用,与 start_vllm_decode.sh
# 的 DATA_PARALLEL_SIZE>1 条件守护对齐;DECODE_DP_SIZE=1(独立引擎,全部实例监听 7100)时禁用偏移——
# 否则 rank table 排在非首位的实例会探 7100+index 的不存在端口,readiness 永久失败
# (实测 2P2D 独立引擎: group 2 index 1 实例探 7101 connection refused,实例永不就绪)
DECODE_START_PORT="${DECODE_START_PORT:-7100}"
DECODE_DP_SIZE="${DECODE_DP_SIZE:-1}"
if [ -n "${PORT:-}" ]; then
    PORT="${PORT}"
elif [ "${DECODE_DP_SIZE}" -gt 1 ] && [ -n "${GLOBAL_RANK_TABLE_FILE_PATH:-}" ]; then
    _dp_rank=$(PYTHONUNBUFFERED=1 python3 -c "
import json,os
with open(os.getenv('GLOBAL_RANK_TABLE_FILE_PATH')) as f: rt=json.load(f)
servers=rt['server_group_list'][2]['server_list']
pod_ip=os.getenv('POD_IP','')
for i,s in enumerate(servers):
    if s.get('server_ip')==pod_ip:
        print(i); break
else:
    print(0)
" 2>/dev/null || echo 0)
    PORT=$((DECODE_START_PORT + _dp_rank))
else
    PORT="${DECODE_START_PORT}"
fi
PROBE_TYPE="${1:-readiness}"   # startup / liveness / readiness

# vllm 的 OpenAI 兼容服务 /health 返回 200 OK 即健康
# decode 每节点独立暴露 API(文档 4P4D: D0-D3 各自 API),始终探本地 /health
check_health() {
    curl -sf --max-time 5 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1
    return $?
}

# vllm 进程存活检查(startup/liveness 共用)
check_process() {
    pgrep -f "vllm serve" >/dev/null 2>&1 || pgrep -f "vllm.entrypoints.openai.api_server" >/dev/null 2>&1 || pgrep -f "vllm.v1.worker" >/dev/null 2>&1 || pgrep -f "base_worker.py" >/dev/null 2>&1
    return $?
}

case "${PROBE_TYPE}" in
    startup|liveness)
        # 启动初期与运行期均查进程,避免 /health 未就绪或偶发抖动杀实例
        check_process
        exit $?
        ;;
    readiness)
        # vllm 首次启动慢(init engine 3-13 分钟),/health 在 Application startup complete 前返回 503
        # readiness 探 HTTP /health,依赖 startup 探针(进程检查)通过后才开始 readiness;startup 延迟 300s + 失败次数 300 窗口覆盖首次启动
        check_health
        exit $?
        ;;
    *)
        echo "[ERROR] 未知探针类型: ${PROBE_TYPE}(应为 startup/liveness/readiness)" >&2
        exit 1
        ;;
esac
