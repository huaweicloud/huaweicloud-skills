#!/bin/bash
# ModelArts 健康检查脚本(PD 分离 prefill 专用;startup/liveness/readiness 三类探针)
# 禁用 set -e: 探针脚本须由探针逻辑控制返回码,curl 失败不应立即退出脚本

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
# 端口与启动脚本一致(prefill 默认 8080;envs 已注入 PORT 时以注入值为准)
PORT="${PORT:-8080}"
PROBE_TYPE="${1:-readiness}"   # startup / liveness / readiness

# vllm 的 OpenAI 兼容服务 /health 返回 200 OK 即健康
check_health() {
    local target_ip="127.0.0.1"
    # prefill 单元内部 master/worker 经 get_master_ip.py 1 判定:
    # - prefill worker(--headless,单元内多实例): 不监听 API,探 group 1 master /health
    # - prefill master: 解析 group 1 首 server=自身 IP,等同探本地 /health
    # rank table 未注入时退回本地 127.0.0.1 兜底(原行为)
    if [ -n "${GLOBAL_RANK_TABLE_FILE_PATH:-}" ]; then
        target_ip=$(PYTHONUNBUFFERED=1 python3 -c "
import json,os
try:
    with open(os.getenv('GLOBAL_RANK_TABLE_FILE_PATH')) as f: rt=json.load(f)
    print(rt['server_group_list'][1]['server_list'][0]['server_ip'])
except Exception:
    print('127.0.0.1')
" 2>/dev/null || echo "127.0.0.1")
        # worker 探 master 时,PORT 必须用 master 的 API port(8080),非本地 PORT
        PORT=8080
    fi
    curl -sf --max-time 5 "http://${target_ip}:${PORT}/health" >/dev/null 2>&1
    return $?
}

# vllm 进程存活检查(startup/liveness 共用;含 worker 子进程模式,单元内 worker --headless 场景)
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
