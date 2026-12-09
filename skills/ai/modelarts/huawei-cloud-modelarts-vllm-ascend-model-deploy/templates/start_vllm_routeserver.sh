#!/bin/bash
# vllm-ascend PD 分离 routeserver 专用启动模板(RouteServer 单例,不运行 vllm serve,不消耗 NPU 卡,实例数只能为 1)
# RouteServer 由镜像提供(镜像内含 route-server/config_generator/模板/pipelines/metrics 及 bash),脚本不再携带任何二进制

set -e

CUR_DIR=$(cd "$(dirname "$0")" && pwd)

# ---------- routeserver 角色: RouteServer 单例,不运行 vllm serve ----------
# RouteServer 推理编排前端: 接收客户端请求,PD 请求层编排(prefill 改写/decode 注入 KV)+ 调度 + 健康检查
# routeserver 不消耗 NPU 卡,实例数只能为 1
# prefill/decode master 集合按部署模式推导(官网 PD 多 P = 外部 DP 语义: 每个 P 实例都是完整
# API server,代理接收全部 prefiller 端点,pd_disaggregation 文档"--prefiller-ports: 所有 prefiller
# 端口";仅单引擎跨实例 DP(组内 master+headless worker)时只有 head master 接受请求,其余实例为
# --headless worker 不接受请求;非 MoE 模型 vLLM 强制引擎独立(dp=1),必须用独立引擎模式):
#   PREFILL_DP_SIZE/DECODE_DP_SIZE 默认 1=独立引擎(全部实例均为 master 接受请求);
#   >1=单引擎跨实例 DP(仅组内首实例为 master),须与 prefill/decode 脚本取值一致
# routeserver hosts/ports 推导优先级: ① GLOBAL_RANK_TABLE_FILE_PATH 注入时从 rank table 解析(group 1=prefill,group 2=decode)
#   ② envs 兜底注入 PREFILLER_HOSTS_ENV/PREFILLER_PORTS_ENV/DECODER_HOSTS_ENV/DECODER_PORTS_ENV
#   (ModelArts PD 分离未必注入 rank table,部署单元 envs 经 PREFILLER_HOSTS_ENV 等兜底)
ROUTESERVER_PORT="${ROUTESERVER_PORT:-8080}"
PREFILLER_START_PORT="${PREFILLER_START_PORT:-8080}"
DECODER_START_PORT="${DECODER_START_PORT:-7100}"
PREFILL_DP_SIZE="${PREFILL_DP_SIZE:-1}"
DECODE_DP_SIZE="${DECODE_DP_SIZE:-1}"
export PREFILL_DP_SIZE DECODE_DP_SIZE
PREFILLER_HOSTS="${PREFILLER_HOSTS_ENV:-}"
PREFILLER_PORTS="${PREFILLER_PORTS_ENV:-}"
DECODER_HOSTS="${DECODER_HOSTS_ENV:-}"
DECODER_PORTS="${DECODER_PORTS_ENV:-}"
if [ -n "${GLOBAL_RANK_TABLE_FILE_PATH:-}" ]; then
    # 等待 rank table status=completed 再解析: routeserver(0 卡)秒级启动,读未完成的 rank table
    # 会漏注册后启动的实例(实测 PD 1P1D routeserver 只注册到一半 decoder);
    # 超时(600s)后退回 envs 兜底,envs 也为空则由下方错误分支退出
    _rt_waited=0
    _derived=""
    while true; do
        _derived=$(PYTHONUNBUFFERED=1 python3 -c "
import json,os
try:
    with open(os.getenv('GLOBAL_RANK_TABLE_FILE_PATH')) as f: rt=json.load(f)
    if rt.get('status') != 'completed': raise ValueError('status not completed')
    g1=rt['server_group_list'][1]['server_list']; g2=rt['server_group_list'][2]['server_list']
    if not g1 or not g2: raise ValueError('empty group')
    ms=g1[:1] if int(os.getenv('PREFILL_DP_SIZE','1') or 1)>1 else g1
    print(' '.join(s['server_ip'] for s in ms)); print(' '.join(s['server_ip'] for s in g2))
except Exception:
    pass
" 2>/dev/null)
        if [ -n "${_derived}" ]; then break; fi
        if [ "${_rt_waited}" -ge 600 ]; then
            echo "[WARN] routeserver 等待 rank table completed 超时(600s),退回 envs 兜底推导" >&2
            break
        fi
        sleep 5
        _rt_waited=$((_rt_waited + 5))
    done
    _prefill_masters=$(echo "${_derived}" | sed -n '1p')
    _decode_ips=$(echo "${_derived}" | sed -n '2p')
    if [ -n "${_prefill_masters}" ]; then PREFILLER_HOSTS="${_prefill_masters}"; fi
    if [ -n "${_decode_ips}" ]; then DECODER_HOSTS="${_decode_ips}"; fi
fi
if [ -z "${PREFILLER_HOSTS}" ] || [ -z "${DECODER_HOSTS}" ]; then
    echo "[ERROR] routeserver 角色无法推导 PREFILLER_HOSTS/DECODER_HOSTS(rank table 未注入或解析失败,envs 兜底也为空)" >&2
    echo "  诊断: GLOBAL_RANK_TABLE_FILE_PATH='${GLOBAL_RANK_TABLE_FILE_PATH:-<empty>}' CUR_DIR='${CUR_DIR}'" >&2
    echo "  排查: ① rank table 未注入 → 部署单元 envs 注入 PREFILLER_HOSTS_ENV/PREFILLER_PORTS_ENV/DECODER_HOSTS_ENV/DECODER_PORTS_ENV;② rank table 注入但解析失败 → 检查 server_group_list 结构(预期 [1]=prefill [2]=decode)" >&2
    exit 1
fi
# ports 统一按模式补齐(envs 显式 PREFILLER_PORTS/DECODER_PORTS 优先):
#   prefill master 恒为 PREFILLER_START_PORT(独立引擎每实例 PORT=起始端口;单引擎跨实例 DP 的
#   head master 同为起始端口,headless worker 不监听);
#   decode 独立引擎全部 DECODE_START_PORT,单引擎跨实例 DP(>1)按本地 DP rank 递增(官网 V8)
if [ -n "${PREFILLER_HOSTS}" ] && [ -z "${PREFILLER_PORTS}" ]; then
    _p_ports=""
    for _ip in ${PREFILLER_HOSTS}; do
        _p_ports="${_p_ports} ${PREFILLER_START_PORT}"
    done
    PREFILLER_PORTS="${_p_ports# }"
fi
if [ -n "${DECODER_HOSTS}" ] && [ -z "${DECODER_PORTS}" ]; then
    _d_ports=""
    _d_idx=0
    for _ip in ${DECODER_HOSTS}; do
        if [ "${DECODE_DP_SIZE}" -gt 1 ]; then
            _d_ports="${_d_ports} $((DECODER_START_PORT + _d_idx))"
        else
            _d_ports="${_d_ports} ${DECODER_START_PORT}"
        fi
        _d_idx=$((_d_idx + 1))
    done
    DECODER_PORTS="${_d_ports# }"
fi
# 按索引配对 ip:port 组装路由(ports 已按模式补齐,逐项缺省回退起始端口口径),逗号连接
read -r -a _pf_h <<< "${PREFILLER_HOSTS}"; read -r -a _pf_p <<< "${PREFILLER_PORTS}"
read -r -a _dc_h <<< "${DECODER_HOSTS}";  read -r -a _dc_p <<< "${DECODER_PORTS}"
PREFILL_SERVERS=""
for _i in "${!_pf_h[@]}"; do
    _p="${_pf_p[_i]:-${PREFILLER_START_PORT}}"
    PREFILL_SERVERS="${PREFILL_SERVERS:+${PREFILL_SERVERS},}${_pf_h[_i]}:${_p}"
done
DECODE_SERVERS=""
for _i in "${!_dc_h[@]}"; do
    _p="${_dc_p[_i]:-${DECODER_START_PORT}}"
    DECODE_SERVERS="${DECODE_SERVERS:+${DECODE_SERVERS},}${_dc_h[_i]}:${_p}"
done
# ---------- 从镜像定位 RouteServer 制品(镜像内含以下文件,bash 版本镜像) ----------
# 兼容镜像内不同布局: 优先环境变量覆盖,其次在常见路径/config_generator 与 PATH 中查找
_first_exist() { for _p in "$@"; do [ -n "${_p}" ] && [ -e "${_p}" ] && { echo "${_p}"; return 0; }; done; return 1; }
RS_HOME="${RS_HOME:-/opt/route-server}"
RS_DEPLOY="${RS_DEPLOY:-${RS_HOME}/deploy}"
RS_BIN="${RS_BIN:-$(_first_exist /usr/local/bin/route-server "${RS_DEPLOY}/route-server/bin/route-server" "$(command -v route-server 2>/dev/null || true)" || true)}"
RS_CFG_GEN="${RS_CFG_GEN:-$(_first_exist "${RS_DEPLOY}/config_generator" /usr/local/bin/config_generator "$(command -v config_generator 2>/dev/null || true)" || true)}"
RS_TEMPLATE="${RS_TEMPLATE:-$(_first_exist "${RS_DEPLOY}/route-server-template.yaml" || true)}"
for _need in "route-server:${RS_BIN}" "config_generator:${RS_CFG_GEN}" "route-server-template.yaml:${RS_TEMPLATE}"; do
    _name="${_need%%:*}"; _path="${_need#*:}"
    if [ -z "${_path}" ] || [ ! -e "${_path}" ]; then
        echo "[ERROR] RouteServer 镜像缺少必需文件 ${_name}(期望路径 ${_path:-未找到});镜像内制品布局须含 route-server/config_generator/route-server-template.yaml" >&2
        exit 1
    fi
done
# 可写工作目录(容器 rootfs 可能只读,生成配置须写 /tmp),config_generator 输出到 <target>/config/route-server.yaml
WORK_DIR="${ROUTESERVER_WORK_DIR:-/tmp/route-server}"
CFG_DIR="${WORK_DIR}/config"
mkdir -p "${CFG_DIR}"
# 生成 route-server.yaml(singleton/PD/pipeline;prefill/decode 为运行时从 rank table 推导的地址,模板与 pipelines/metrics 来自镜像)
if ! "${RS_CFG_GEN}" \
    --template "${RS_TEMPLATE}" \
    --target "${WORK_DIR}" --name route-server-pd \
    --host 0.0.0.0 --port "${ROUTESERVER_PORT}" \
    --prefills "${PREFILL_SERVERS}" --decodes "${DECODE_SERVERS}" \
    --mode singleton --infer-mode PD --infer-module-version pipeline; then
    echo "[ERROR] config_generator 生成 route-server.yaml 失败(prefills=${PREFILL_SERVERS} decodes=${DECODE_SERVERS})" >&2
    exit 1
fi
# pipeline 引擎从 config 目录加载 pipelines 与指标配置(镜像 deploy 目录布局)
if [ -d "${RS_DEPLOY}/pipelines" ]; then cp -rf "${RS_DEPLOY}/pipelines" "${CFG_DIR}/pipelines"; fi
if compgen -G "${RS_DEPLOY}/metrics_config_vllm_*.yaml" >/dev/null 2>&1; then cp -f "${RS_DEPLOY}"/metrics_config_vllm_*.yaml "${CFG_DIR}/"; fi
export ENV_ROUTE_SERVER_CONFIG_PATH="${CFG_DIR}"
echo "[pd-routeserver] Starting RouteServer(image) on port ${ROUTESERVER_PORT} (prefills=${PREFILL_SERVERS} decodes=${DECODE_SERVERS})"
exec "${RS_BIN}"
