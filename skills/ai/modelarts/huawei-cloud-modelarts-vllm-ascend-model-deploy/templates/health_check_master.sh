#!/bin/bash
# ModelArts 健康检查脚本(multi_node master 专用;startup/liveness/readiness 三类探针)
# 禁用 set -e: 探针脚本须由探针逻辑控制返回码,curl 失败不应立即退出脚本

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
# 端口与启动脚本一致(master 默认 8080;envs 已注入 PORT 时以注入值为准)
PORT="${PORT:-8080}"
PROBE_TYPE="${1:-readiness}"   # startup / liveness / readiness

# vllm 的 OpenAI 兼容服务 /health 返回 200 OK 即健康
# master 恒为 group 0 流量入口,直接探本地 /health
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
