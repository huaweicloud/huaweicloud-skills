#!/bin/bash
# ModelArts 健康检查脚本(PD 分离 routeserver 专用;startup/liveness/readiness 三类探针)
# 禁用 set -e: 探针脚本须由探针逻辑控制返回码,curl 失败不应立即退出脚本

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
# RouteServer 监听端口(默认 8080;envs 已注入 PORT 时以注入值为准)
PORT="${PORT:-8080}"
PROBE_TYPE="${1:-readiness}"   # startup / liveness / readiness

# RouteServer 原生 readiness 端点(判定 prefill≥1 且 decode≥1 就绪,后端未就绪前入口不接流量)
check_health() {
    curl -sf --max-time 5 "http://127.0.0.1:${PORT}/internal/worker/readiness" >/dev/null 2>&1
    return $?
}

# RouteServer 进程存活检查(startup/liveness 共用)
check_process() {
    pgrep -f "route-server" >/dev/null 2>&1
    return $?
}

case "${PROBE_TYPE}" in
    startup|liveness)
        # 启动初期与运行期均查进程,避免 /health 未就绪或偶发抖动杀实例
        check_process
        exit $?
        ;;
    readiness)
        # RouteServer readiness 判定后端 prefill≥1 且 decode≥1 就绪(pipeline 引擎内部实现),
        # 依赖 startup 探针(进程检查)通过后才开始 readiness;startup 延迟 300s + 失败次数 300 窗口覆盖
        check_health
        exit $?
        ;;
    *)
        echo "[ERROR] 未知探针类型: ${PROBE_TYPE}(应为 startup/liveness/readiness)" >&2
        exit 1
        ;;
esac
