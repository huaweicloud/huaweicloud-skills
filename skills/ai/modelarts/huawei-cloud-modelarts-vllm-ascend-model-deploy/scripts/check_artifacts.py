#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验 ModelArts 部署产物的可用性(硬性 FAIL)与性能(软性 WARN)。

可用性: 文件齐全、LF 行尾、bash 语法、启动命令用 bash、权重自检、端口/探针一致、
多节点/PD 适配、相对路径定位、角色专属参数归属。
性能: 对照 --doc-params 模型文档推荐参数与昇腾环境变量,提示缺失项。
退出码: 0=全通过, 1=有 FAIL, 2=参数错误
"""

import argparse
import json
import os
import re
import subprocess
import sys

# ---------- 检查项定义 ----------
# 可用性检查(硬性): (编号, 标题, 检查函数)
HARD_CHECKS = []

# 性能检查(软性): (编号, 标题, 检查函数)
SOFT_CHECKS = []

# 自检结果计数(_fail/_warn 调用即计数,main() 每次运行前重置)
FAIL_COUNT = 0
WARN_COUNT = 0


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _fail(msg):
    global FAIL_COUNT
    FAIL_COUNT += 1
    print(f"  [FAIL] {msg}")


def _warn(msg):
    global WARN_COUNT
    WARN_COUNT += 1
    print(f"  [WARN] {msg}")


def _pass(msg=""):
    print(f"  [PASS] {msg}" if msg else "  [PASS]")


# ---------- 可用性检查(硬性) ----------

def c01_file_completeness(ctx):
    """1.1 产物文件齐全(按部署形态的角色脚本布局;pd 的 RouteServer 由镜像提供,产物目录不含二进制制品)。"""
    art_dir = ctx["artifact_dir"]
    deploy_form = ctx["deploy_form"]
    dp_size = ctx.get("dp_size") or 1
    # PD 分离的 RouteServer 由镜像提供(镜像内含 route-server/config_generator/模板/pipelines/metrics),
    # 产物目录只含脚本,不再要求 routeserver/ 二进制制品包
    if ctx.get("is_unified"):
        # 定制 PD 统一脚本布局(统一 start_vllm.sh + VLLM_ROLE 分支,部署时经 --role-extra-json 逐单元覆盖 cmd)
        need = ["start_vllm.sh", "health_check.sh"]
        if dp_size > 1:
            need.append("get_master_ip.py")
    elif deploy_form == "single":
        need = ["start_vllm.sh", "health_check.sh"]
    elif deploy_form == "multi_node":
        # 角色专用脚本布局: master/worker 各自专用启动/探针脚本;
        # DP>1(多实例)时需要 get_master_ip.py 做 rank table 主从判定,DP=1 不需要
        need = ["start_vllm_master.sh", "start_vllm_worker.sh",
                "health_check_master.sh", "health_check_worker.sh"]
        if dp_size > 1:
            need.append("get_master_ip.py")
    else:
        # pd 标准角色布局: routeserver/prefill/decode 专用启动/探针脚本;
        # get_master_ip.py 不论 DP=1 或 DP>1 均强制复制(见 SKILL.md 3.4 复制规则)
        need = ["start_vllm_routeserver.sh", "start_vllm_prefill.sh", "start_vllm_decode.sh",
                "health_check_routeserver.sh", "health_check_prefill.sh", "health_check_decode.sh",
                "get_master_ip.py"]
    missing = [f for f in need if not os.path.isfile(os.path.join(art_dir, f))]
    if missing:
        return _fail(f"产物目录 {art_dir} 缺少文件: {', '.join(missing)}"
                     f"(部署形式 {deploy_form} DP={dp_size} 需要 {', '.join(need)})")
    _pass(f"产物文件齐全: {', '.join(need)} (DP={dp_size})")


def c02_lf_line_ending(ctx):
    """1.2 LF 行尾(禁 CRLF,否则 bash 报 $'\\r': command not found)。"""
    art_dir = ctx["artifact_dir"]
    bad = []
    for root, _, files in os.walk(art_dir):
        for f in files:
            if f.endswith(".sh") or f.endswith(".py"):
                p = os.path.join(root, f)
                with open(p, "rb") as fh:
                    if b"\r\n" in fh.read():
                        bad.append(f)
    if bad:
        return _fail(f"存在 CRLF 行尾: {', '.join(bad)}。转 LF 后重新校验。")
    _pass("全部 .sh/.py 文件为 LF 行尾")


def c03_bash_syntax(ctx):
    """1.3 bash -n 语法检查(全部启动/探针 .sh 产物脚本逐个检查)。"""
    art_dir = ctx["artifact_dir"]
    bad = []
    for root, _, files in os.walk(art_dir):
        for f in sorted(files):
            if not f.endswith(".sh"):
                continue
            rel = os.path.relpath(os.path.join(root, f), art_dir).replace(os.sep, "/")
            # Windows(Git Bash)下 bash 不识别盘符绝对路径(如 O:/...),先 cd 到
            # 产物目录再用相对路径执行 bash -n
            r = subprocess.run(["bash", "-n", rel], capture_output=True, text=True,
                               cwd=art_dir)
            if r.returncode != 0:
                bad.append(f"{rel}: {r.stderr.strip()}")
    if bad:
        return _fail("bash 语法错误: " + "; ".join(bad))
    _pass("全部启动/探针 .sh 产物脚本通过 bash -n 语法检查")


def c04_bash_array_not_sh(ctx):
    """1.4 脚本用 bash 数组(禁 sh 执行)。检查 shebang 与 MODEL_ARGS 数组(routeserver.sh 豁免)。"""
    problems = []
    for f in ctx["vllm_start_files"]:
        p = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(p):
            problems.append(f"{f} 不存在")
            continue
        content = _read(p)
        if "MODEL_ARGS=(" in content:
            _pass(f"{f} 使用 bash 数组 MODEL_ARGS=(...)")
        else:
            problems.append(f"{f} 未找到 bash 数组 MODEL_ARGS=( 定义(脚本可能被 sh 执行时语法错误)")
    if problems:
        return _fail("; ".join(problems))


def c05_model_weight_check(ctx):
    """1.5 权重挂载自检(逐 vllm 承载脚本检查 config.json 存在性校验;routeserver.sh 豁免)。"""
    problems = []
    for f in ctx["vllm_start_files"]:
        p = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(p):
            continue
        content = _read(p)
        if "config.json" in content and "MODEL_PATH" in content:
            _pass(f"{f} 内置权重挂载自检(config.json + MODEL_PATH)")
        else:
            problems.append(f"{f} 缺少权重挂载自检(应检查 ${{MODEL_PATH}}/config.json 存在)")
    if problems:
        return _fail("; ".join(problems))


def c06_port_consistency(ctx):
    """1.6 监听端口一致(默认 8080;prefill/decode 按角色端口推导式校验)。"""
    art_dir = ctx["artifact_dir"]
    expect = str(ctx.get("expect_port", 8080))
    problems = []
    # 启动脚本: master/single/定制 unified 按原正则校验默认 PORT;
    # prefill/decode 起始端口已在脚本内内置默认值,改查 PORT 推导式
    for f in ctx["vllm_start_files"]:
        p = os.path.join(art_dir, f)
        if not os.path.isfile(p):
            continue
        content = _read(p)
        if f == "start_vllm_prefill.sh":
            if "PORT=$((VLLM_START_PORT + DP_START_RANK))" not in content:
                problems.append(f"{f} 缺少 PORT=$((VLLM_START_PORT + DP_START_RANK)) 推导式")
        elif f == "start_vllm_decode.sh":
            if "PORT=$((DECODE_START_PORT + DP_START_RANK))" not in content:
                problems.append(f"{f} 缺少 PORT=$((DECODE_START_PORT + DP_START_RANK)) 推导式")
        else:
            m = re.search(r'PORT="\$\{PORT:-(:?\d+)\}"', content)
            if m and m.group(1) != expect:
                problems.append(f"{f} 默认 PORT={m.group(1)} != 期望 {expect}")
    # 探针脚本: master/worker/prefill/routeserver 默认 8080(decode 归 H22 按 rank 推导)
    for f in ctx["health_files"]:
        p = os.path.join(art_dir, f)
        if not os.path.isfile(p) or f == "health_check_decode.sh":
            continue
        content = _read(p)
        m = re.search(r'PORT="\$\{PORT:-(:?\d+)\}"', content)
        if m and m.group(1) != expect:
            problems.append(f"{f} 默认 PORT={m.group(1)} != 期望 {expect}")
    if problems:
        return _fail("; ".join(problems))
    _pass(f"启动/探针脚本默认 PORT 一致 = {expect}(prefill/decode 按角色端口推导式校验)")


def c07_probe_cmd(ctx):
    """1.7 探针命令一致性(每个 health 脚本含 startup|readiness|liveness 三类探针分支)。"""
    art_dir = ctx["artifact_dir"]
    problems = []
    for f in ctx["health_files"]:
        health = os.path.join(art_dir, f)
        if not os.path.isfile(health):
            problems.append(f"{f} 不存在")
            continue
        content = _read(health)
        for probe in ("startup", "liveness", "readiness"):
            if f'"{probe}"' not in content and f"'{probe}'" not in content and probe not in content:
                problems.append(f"{f} 缺少 {probe} 探针分支")
                break
    if problems:
        return _fail("; ".join(problems))
    _pass("全部探针脚本包含 startup/liveness/readiness 三类探针分支")


def c08_multi_node_adaptation(ctx):
    """1.8 多实例/PD 适配: get_master_ip.py 存在且被引用,且调用被条件包裹(逐启动脚本)。

    统一规则: 数据并行总数 DP>1(多实例)时需要 get_master_ip.py 做 rank table 主从判定;
    DP=1(单实例)时启动/探针脚本的 get_master_ip 调用均被
    DATA_PARALLEL_SIZE>1 或 GLOBAL_RANK_TABLE_FILE_PATH 条件包裹跳过,不需要该文件
    (见 SKILL.md 3.3 探针行为与 3.4 复制规则)。
    调用未被条件包裹直接 FAIL: DP=1 时会触发 get_master_ip.py fallback 噪声 + 浪费 Python 启动开销,
    违反 SKILL.md 3.3/3.4 设计意图(应跳过而非 fallback)。
    routeserver.sh 不运行 vllm serve,不引用 get_master_ip.py,不在校验范围。
    """
    deploy_form = ctx["deploy_form"]
    art_dir = ctx["artifact_dir"]
    if deploy_form not in ("multi_node", "pd"):
        _pass("非多实例/PD 形式,跳过 master/worker 检查")
        return
    dp_size = ctx.get("dp_size") or 1
    problems = []
    for f in ctx["vllm_start_files"]:
        p = os.path.join(art_dir, f)
        if not os.path.isfile(p):
            problems.append(f"{f} 不存在")
            continue
        content = _read(p)
        # 提取实际调用行:含 python3 ... get_master_ip.py 的非注释行
        call_lines = [
            line for line in content.splitlines()
            if "get_master_ip.py" in line
            and "python3" in line
            and not line.lstrip().startswith("#")
        ]
        if dp_size <= 1:
            # DP=1 时所有 get_master_ip.py 调用必须被条件包裹:调用行所在上下文须含
            # DATA_PARALLEL_SIZE>1 或 GLOBAL_RANK_TABLE_FILE_PATH 条件判定
            unguarded = []
            for line in call_lines:
                idx = content.splitlines().index(line)
                ctx_block = "\n".join(content.splitlines()[max(0, idx-15):idx+1])
                if ("DATA_PARALLEL_SIZE" not in ctx_block
                        and "GLOBAL_RANK_TABLE_FILE_PATH" not in ctx_block):
                    unguarded.append(line.strip())
            if unguarded:
                problems.append(
                    f"DP={dp_size}(单实例)但 {f} 含未被条件包裹的 get_master_ip.py 调用:"
                    f" {unguarded}——调用应被 DATA_PARALLEL_SIZE>1 或 GLOBAL_RANK_TABLE_FILE_PATH 条件包裹跳过"
                    f"(见 SKILL.md 3.3 探针行为与 3.4 复制规则)"
                )
            continue
        if "get_master_ip.py" not in content:
            problems.append(f"{deploy_form} DP={dp_size}>1 但 {f} 未引用 get_master_ip.py")
    if dp_size > 1 and not os.path.isfile(os.path.join(art_dir, "get_master_ip.py")):
        problems.append(f"启动脚本引用 get_master_ip.py 但产物目录缺少该文件(DP={dp_size}>1)")
    if problems:
        return _fail("; ".join(problems))
    if dp_size <= 1:
        _pass(f"DP={dp_size}(单实例),各启动脚本 get_master_ip.py 调用均被条件包裹跳过")
    else:
        _pass(f"DP={dp_size}>1,get_master_ip.py 存在且被各启动脚本引用")


def c09_pd_role_adaptation(ctx):
    """1.9 PD 分离: 角色由 cmd 指向的脚本文件名区分(标准布局 routeserver.sh 承载 RouteServer,
    prefill/decode.sh 全文无 VLLM_ROLE;定制统一脚本布局保留 VLLM_ROLE 分支)。"""
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 分离形式,跳过 PD 角色布局检查")
        return
    art_dir = ctx["artifact_dir"]
    if ctx.get("is_unified"):
        # 定制 PD 统一脚本布局: 统一 start_vllm.sh 保留 VLLM_ROLE 角色分支
        start = os.path.join(art_dir, "start_vllm.sh")
        if not os.path.isfile(start):
            return _fail("pd 定制统一脚本布局但 start_vllm.sh 不存在")
        content = _read(start)
        if "VLLM_ROLE" not in content:
            return _fail("pd 定制统一脚本布局但 start_vllm.sh 未包含 VLLM_ROLE 角色分支")
        _pass("pd 定制统一脚本布局: start_vllm.sh 包含 VLLM_ROLE 角色分支(routeserver/prefill/decode)")
        return
    problems = []
    routeserver_p = os.path.join(art_dir, "start_vllm_routeserver.sh")
    if not os.path.isfile(routeserver_p):
        return _fail("pd 标准布局缺少 start_vllm_routeserver.sh(角色由 cmd 指向的脚本文件名区分)")
    routeserver_content = _read(routeserver_p)
    # RouteServer 由镜像提供: 启动脚本须以镜像方式启动(config_generator/route-server 来自镜像),且不得回归旧二进制制品
    if "config_generator" not in routeserver_content or not re.search(r'exec\s+["]?\$\{?RS_BIN', routeserver_content):
        problems.append("start_vllm_routeserver.sh 未以镜像启动 RouteServer(缺 config_generator 调用或 exec 镜像内 route-server)")
    if "route-server-linux-" in routeserver_content or "config_generator-linux-" in routeserver_content:
        problems.append("start_vllm_routeserver.sh 仍引用旧二进制制品(route-server-linux-/config_generator-linux-),须改为镜像启动")
    for f in ("start_vllm_prefill.sh", "start_vllm_decode.sh"):
        p = os.path.join(art_dir, f)
        if not os.path.isfile(p):
            problems.append(f"{f} 不存在")
            continue
        if "VLLM_ROLE" in _read(p):
            problems.append(f"{f} 全文含 VLLM_ROLE(角色应由 cmd 指向的脚本文件名区分,禁止 envs 注入)")
    if problems:
        return _fail("; ".join(problems))
    _pass("pd 标准布局: routeserver.sh 承载 RouteServer,prefill/decode.sh 全文无 VLLM_ROLE(角色由脚本文件名区分)")


def c10_relative_path(ctx):
    """1.10 脚本内文件引用相对定位(禁硬编码 /code/)。"""
    art_dir = ctx["artifact_dir"]
    bad = []
    for f in list(ctx["start_files"]) + list(ctx["health_files"]):
        p = os.path.join(art_dir, f)
        if not os.path.isfile(p):
            continue
        content = _read(p)
        # 只检查非注释行的硬编码路径(注释中的"/code/"(如"禁止硬编码 /code/")
        # 是说明文字,不算违规)
        for line in content.splitlines():
            line_stripped = line.strip()
            if not line_stripped or line_stripped.startswith("#"):
                continue
            if re.search(r'(?<![A-Za-z])/code/(?!health_check|start_vllm|get_master_ip)', line):
                bad.append(f)
                break
    if bad:
        return _fail(f"{', '.join(bad)} 存在硬编码路径(/code/ 等),必须用 $(dirname \"$0\") 相对定位")
    _pass("脚本内文件引用使用相对定位")


def _normalize_json_value(val):
    """规范化 JSON 值用于跨字面差异匹配。

    脚本中 JSON 参数常以 bash 单引号包裹 + 内部双引号 + 空格形式出现
    (如 --speculative-config '{"method": "qwen3_5_mtp", ...}'),
    而 --doc-params 传入的 JSON 字符串可能无空格/引号顺序不同,
    字面子串匹配会误判 FAIL。规范化为去空格 + 去引号后的 token 集合。
    """
    if not isinstance(val, str) or not val:
        return val
    try:
        parsed = json.loads(val)
        return json.dumps(parsed, sort_keys=True, separators=(",", ":"))
    except (json.JSONDecodeError, TypeError):
        return val.strip()


def _extract_script_json_values(content, key):
    """从脚本内容提取 key 对应的 JSON 字面值(支持单/双引号包裹)。

    匹配 `--key '{...}'` 或 `--key "{...}"` 或 `--key={...}` 形式,
    返回规范化后的 JSON 字符串列表(无匹配时返回空列表)。
    """
    values = []
    # 匹配 --key 后跟单引号或双引号包裹的 JSON 对象/数组
    pattern = rf'{re.escape(key)}\s+[\'"]({{\s*.*?\s*}}|\[\s*.*?\s*\])[\'"]'
    for m in re.finditer(pattern, content, re.DOTALL):
        values.append(_normalize_json_value(m.group(1)))
    # 匹配 --key={...} 形式
    pattern_eq = rf'{re.escape(key)}=([\'"]?)({{\s*.*?\s*}}|\[\s*.*?\s*\])\1'
    for m in re.finditer(pattern_eq, content, re.DOTALL):
        values.append(_normalize_json_value(m.group(2)))
    return values


def c11_doc_params_hard(ctx):
    """1.11 模型文档必备参数齐全(经 --doc-params 传入)。

    JSON 值匹配采用规范化比较(去空格 + 去引号顺序差异),
    避免 --doc-params 传入的 JSON 字面空格/引号与脚本中不一致导致误判 FAIL。
    下划线开头的元字段(如 _topology)不参与内容比对,仅做拓扑一致性 WARN——
    实测 GLM-5.2 PD 示例的 max-model-len=135000 属 TP1/PCP16/PP2 跨节点拓扑
    (PCP16 把 KV 切到 16 rank),移植到 TP16 单节点独立引擎拓扑后 KV 装不下
    启动即崩;跨拓扑参数(max-model-len/max-num-batched-tokens/max-num-seqs/
    并行度)必须按目标拓扑的文档示例重新推导,禁止跨拓扑照抄。
    """
    doc_params = ctx.get("doc_params") or {}
    if not doc_params:
        _pass("未提供 --doc-params,跳过模型文档参数对照(建议提供)")
        return
    # 拓扑来源元字段一致性 WARN(doc-params 应带 _topology 标注参数来源拓扑)
    topo = doc_params.get("_topology")
    if topo and ctx.get("tp_size"):
        m = re.search(r'TP\s*(\d+)', str(topo))
        if m and int(m.group(1)) != ctx["tp_size"]:
            _warn(f"doc-params _topology={topo} 与 --tp-size={ctx['tp_size']} 不一致——"
                  f"跨拓扑移植的参数(max-model-len/max-num-batched-tokens/max-num-seqs/并行度)"
                  f"须按目标拓扑的文档示例重新推导,禁止跨拓扑照抄")
    problems = []
    for f in ctx["vllm_start_files"]:
        p = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(p):
            continue
        content = _read(p)
        missing = []
        for key, val in doc_params.items():
            if not key.startswith("--"):
                continue   # 元字段(_topology 等)不参与内容比对
            if key not in content:
                missing.append(f"{key}={val}")
                continue
            if not (isinstance(val, str) and val):
                continue
            # JSON 值: 规范化后比较(脚本中提取的 JSON 值 vs --doc-params 传入值)
            if val.lstrip().startswith(("{", "[")):
                script_values = _extract_script_json_values(content, key)
                normalized_val = _normalize_json_value(val)
                if normalized_val not in script_values:
                    missing.append(f"{key}={val}")
            else:
                if val not in content:
                    missing.append(f"{key}={val}")
        if missing:
            problems.append(f"{f}: {', '.join(missing)}")
    if problems:
        return _fail(f"模型文档推荐参数在启动脚本中缺失: {'; '.join(problems)}"
                     f"(对照 {ctx.get('model_doc_url', '模型文档')})")
    _pass("模型文档推荐参数已全部包含在各启动脚本中")


def c12_tp_size_match(ctx):
    """1.12 TP_SIZE 与文档推荐/资源规格一致(硬性)。

    根因: single/pd 模板 TP_SIZE 默认从 ASCEND_RT_VISIBLE_DEVICES 推导,
    ModelArts 注入单卡(如 "0")时推导为 TP=1,大模型权重装不进单卡显存,
    KV cache 为负 → 启动崩溃(ValueError: No available memory for the cache blocks)。
    multi_node 模板用 TENSOR_PARALLEL_SIZE 变量名,single/pd 用 TP_SIZE,
    旧 S03 正则只匹配 TENSOR_PARALLEL_SIZE,对 TP_SIZE 静默跳过。

    检查逻辑: 同时匹配两种变量名,若提供 --tp-size 则要求脚本默认值一致(FAIL);
    若脚本默认值是从 ASCEND_RT_VISIBLE_DEVICES 推导(非固定数字),则 FAIL 要求改为固定值。
    若提供 --num-attention-heads(模型注意力头数),则要求 TP 能被头数整除(FAIL),
    否则 vLLM 启动硬校验崩溃(实测: Qwen3.8-27B 头数 24 + TP=16 → 24%16≠0 →
    ValueError: Total number of attention heads (24) must be divisible by tensor
    parallel size,master/worker 全部崩溃)。
    """
    tp = ctx.get("tp_size")
    heads = ctx.get("attention_heads")
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        # 匹配两种变量名: TP_SIZE="${TP_SIZE:-N}" 或 TENSOR_PARALLEL_SIZE="${TENSOR_PARALLEL_SIZE:-N}"
        # 用 [^}]+ 匹配到 } 为止(动态推导值含空格/$(...),\S+ 会在空格处截断导致不匹配)
        m = re.search(r'(?:TP_SIZE|TENSOR_PARALLEL_SIZE)="\$\{(?:TP_SIZE|TENSOR_PARALLEL_SIZE):-([^}]+)\}"', content)
        if not m:
            return _fail(f"{f} 未找到 TP_SIZE/TENSOR_PARALLEL_SIZE 变量定义")
        default_val = m.group(1)
        # 若默认值是动态推导(非纯数字),如 $(echo "${ASCEND_RT_VISIBLE_DEVICES}" ...)
        if not default_val.isdigit():
            return _fail(
                f"{f} TP_SIZE 默认值为动态推导('{default_val}'),"
                f"ModelArts 注入 ASCEND_RT_VISIBLE_DEVICES 可能只给单卡导致 TP=1,"
                f"大模型权重装不进单卡显存 → KV cache 为负 → 启动崩溃。"
                f"必须改为模型文档推荐的固定值(如 2/4/8)"
            )
        # 若提供了 --tp-size,要求脚本默认值一致
        if tp is not None and int(default_val) != tp:
            return _fail(
                f"{f} TP_SIZE 默认值={default_val} != 文档推荐/期望 TP={tp}。"
                f"TP_SIZE 直接决定模型权重能否放进显存(权重/TP ≤ 单卡显存),"
                f"不一致会导致 OOM 或 KV cache 为负崩溃"
            )
        # 若提供了 --num-attention-heads,要求 TP 能被头数整除(模型架构硬约束)
        # 头数 % TP == 0 才合法(TP 必须是头数的约数)
        if heads is not None and heads % int(default_val) != 0:
            return _fail(
                f"{f} TP_SIZE={default_val} 不能被模型注意力头数({heads})整除,"
                f"vLLM 启动硬校验失败(实测 Qwen3.8-27B 头数 24 + TP=16 → "
                f"ValueError: Total number of attention heads (24) must be divisible "
                f"by tensor parallel size,master/worker 全部崩溃)。"
                f"TP 必须取头数的约数(如头数 24 → TP ∈ 2/4/6/8/12/24),"
                f"且不超过单节点卡数"
            )
        _pass(f"{f} TP 默认值={default_val}" + (f"(与文档推荐 TP={tp} 一致)" if tp else ""))


def c13_role_specific_args(ctx):
    """1.13 角色专属参数归属校验(角色拆分后按脚本分治)。

    历史根因: 旧版统一脚本设计(master/worker 共享一个 MODEL_ARGS 数组)下,
    master 专属参数混入共享数组会随 worker 获得并与自动追加的 --headless 冲突
    (ValueError: --api-server-count=1 cannot be used with --headless),
    worker 参数解析阶段即崩溃。现版角色拆分(master/worker 专用脚本)后规则分治:
      - multi_node master 脚本: --api-server-count 必填(vLLM ≥0.34 缺省行为
        Defaulting api_server_count to data_parallel_size,master 启动 DP 个
        ApiServer 前端,偏离官方文档 node0 示例 --api-server-count 1);
      - multi_node worker 脚本: 全文不得含 --api-server-count(与 --headless 冲突);
      - 其余各 vllm 承载脚本(worker/pd prefill+decode 单元内部主从分支共享
        MODEL_ARGS): 角色专属参数(--api-server-count/--nnodes/--node-rank/
        --master-addr/--master-port)禁止进入 MODEL_ARGS。
    --headless 由模板 WORKER_OPTS 自动处理,不在检查范围。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form not in ("multi_node", "pd"):
        _pass("非多实例/PD 形式,跳过角色专属参数归属校验")
        return
    blacklist = ["--api-server-count", "--nnodes", "--node-rank",
                 "--master-addr", "--master-port"]
    problems = []
    if deploy_form == "multi_node":
        def _code_only(path):
            """剥离注释行后返回纯代码文本(注释中的关键词不参与归属判定)。"""
            return "\n".join(ln for ln in _read(path).split("\n")
                             if not ln.lstrip().startswith("#"))
        # master 脚本: --api-server-count 必填(模板 exec 段内置 API_SERVER_COUNT 变量)
        master_p = os.path.join(ctx["artifact_dir"], "start_vllm_master.sh")
        if not os.path.isfile(master_p):
            problems.append("start_vllm_master.sh 不存在,无法校验 master 专属参数")
        elif "--api-server-count" not in _code_only(master_p):
            problems.append(
                "start_vllm_master.sh 缺少 --api-server-count(master 专用,模板 exec 段内置 "
                "API_SERVER_COUNT 变量)——vLLM ≥0.34 缺省取 data_parallel_size,"
                "master 启动 DP 个 ApiServer 前端,偏离官方文档 node0 示例 --api-server-count 1"
            )
        # worker 脚本: 代码中不得含 --api-server-count(与自动追加的 --headless 冲突)
        worker_p = os.path.join(ctx["artifact_dir"], "start_vllm_worker.sh")
        if os.path.isfile(worker_p) and "--api-server-count" in _code_only(worker_p):
            problems.append(
                "start_vllm_worker.sh 含 --api-server-count——worker 节点自动追加 --headless,"
                "两者冲突,vllm 参数校验拒绝(--api-server-count=1 cannot be used with "
                "--headless),参数解析阶段即崩溃"
            )
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            problems.append(f"{f} 不存在,无法校验 MODEL_ARGS")
            continue
        content = _read(start)
        m = re.search(r'MODEL_ARGS=\((.*?)\)', content, re.S)
        if not m:
            problems.append(f"{f} 未找到 MODEL_ARGS=(...) 数组定义")
            continue
        # 数组内容按行拆分,忽略注释行
        body_lines = [ln.strip() for ln in m.group(1).splitlines()
                      if ln.strip() and not ln.strip().startswith("#")]
        body_text = " ".join(body_lines)
        found = [b for b in blacklist if re.search(rf'{re.escape(b)}(\s|=|$)', body_text)]
        if found:
            problems.append(
                f"{f} MODEL_ARGS 数组包含角色专属参数: {', '.join(found)}。"
                f"该脚本运行节点会与模板自动追加的 --headless 冲突,vllm 参数校验拒绝"
                f"(如 --api-server-count=1 cannot be used with --headless),"
                f"参数解析阶段即崩溃;master 专属参数应放 master 专用脚本的 exec 段"
            )
    if problems:
        return _fail("; ".join(problems))
    _pass("multi_node master 含 --api-server-count(exec 段);各启动脚本 MODEL_ARGS "
          "未包含角色专属参数(--nnodes/--node-rank/--master-addr/--master-port)")


def c14_headless_dp_lb_match(ctx):
    """1.14 --headless 与 DP LB 模式匹配(vLLM 0.23.0 默认 vs external/hybrid)。

    vLLM 0.23.0 **默认**非 external/hybrid DP LB 模式: worker **必须**追加 --headless,
    否则报 RuntimeError: Remote engine N must use --headless unless in external or
    hybrid dp lb mode(实测 vLLM 0.23.0 + multi_node 2 节点 BF16 部署触发)。
    vLLM ≥ v0.30.0rc1 启用 external/hybrid DP LB 模式时,worker 禁 --headless(报反向错误)。
    DP LB 模式由环境变量 DP_LB_MODE=external|hybrid 显式声明,与 DATA_PARALLEL_SIZE_LOCAL 无关。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form not in ("multi_node", "pd"):
        _pass("非多实例/PD 形式,跳过 --headless 与 DP LB 模式匹配校验")
        return
    # 目标收窄: worker 分支所在脚本——multi_node 为 worker.sh,pd 为 prefill.sh
    # (prefill 单元内部多实例 worker fork),定制统一脚本布局为 start_vllm.sh
    target = {"multi_node": "start_vllm_worker.sh", "pd": "start_vllm_prefill.sh"}[deploy_form]
    if ctx.get("is_unified"):
        target = "start_vllm.sh"
    start = os.path.join(ctx["artifact_dir"], target)
    if not os.path.isfile(start):
        return _fail(f"{target} 不存在,无法校验 --headless 与 DP LB 模式匹配")
    content = _read(start)
    # 必须有 DP_LB_MODE 条件判断分支(以模板 start_vllm_worker.sh / start_vllm_prefill.sh 为准)
    has_dp_lb_mode_check = bool(re.search(r'DP_LB_MODE="\$\{DP_LB_MODE', content))
    has_headless_in_default_branch = bool(
        re.search(r'WORKER_OPTS="--headless"', content)
        and re.search(r'DP_LB_MODE="\$\{DP_LB_MODE', content))
    if not has_dp_lb_mode_check:
        return _fail(
            f"{target} worker 分支未按 DP_LB_MODE 条件判断(以模板 start_vllm_worker.sh / "
            "start_vllm_prefill.sh 为准)。vLLM 0.23.0 默认 DP LB 模式 worker 必须"
            "加 --headless,external/hybrid 模式禁 --headless,需通过 DP_LB_MODE "
            "环境变量区分(与 DATA_PARALLEL_SIZE_LOCAL 无关)"
        )
    if not has_headless_in_default_branch:
        return _fail(
            f"{target} 默认 DP LB 模式分支未追加 --headless。vLLM 0.23.0 默认非 external/hybrid "
            "DP LB 模式: worker 必须加 --headless(实测报 RuntimeError: Remote engine N "
            "must use --headless unless in external or hybrid dp lb mode)"
        )
    # 占位 http.server 扩至全部启动脚本(任一脚本含即 FAIL)
    for f in ctx["start_files"]:
        p = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(p):
            continue
        if re.search(r'python -m http\.server', _read(p)):
            return _fail(
                f"{f} 含占位 http.server——会占用 PORT 与 vLLM --master-port PP/DP 通信冲突,"
                "worker 卡在 distributed_init(详见 references/artifact-check.md H14)"
            )
    _pass(
        f"--headless 按 DP_LB_MODE 条件判定({target} 默认加,external/hybrid 不加);"
        "worker 探针改探 master /health(health_check_worker.sh 经 rank table 解析实现),禁占位 http server"
    )


def c15_quant_weight_match(ctx):
    """1.15 量化参数 × 权重文件交叉校验(硬性)。

    根因: BF16 原版权重无 quant_model_description.json,误带 --quantization ascend
    会启动崩溃(ModelSlim Quantization Config Not Found);w8a8 量化版权重含该文件,
    误漏则推理精度退化。脚本侧的运行时校验是兜底防线,本检查在产物上传前提前拦截。

    校验逻辑:
      --quantization ascend 参数来源(任一存在即视为启用):
        a) MODEL_ARGS 数组中显式出现
        b) EXTRA_ARGS/PD_EXTRA_ARGS 字符串中显式出现
        c) QUANTIZATION 环境变量驱动(multi_node 模板的 QUANT_OPTS)
      检查 start_vllm.sh 是否包含交叉校验代码段(quant_model_description.json),
      以确认模板已注入该防御。
      排序校验(硬性): 交叉校验段必须位于参数数组(MODEL_ARGS/PREFILL_ONLY_ARGS/
      DECODE_ONLY_ARGS)定义**之后**——数组定义前扫描必然展开为空,--quantization
      ascend 永远检测不到,量化版权重每次启动必误报 WARN、非量化权重防护失效
      (实测 PD 2P1D GLM-5.3-W8A8C8-mxfp8 量化版权重三模板旧版启动日志全部误报)。
    """
    problems = []
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        if "quant_model_description.json" not in content:
            problems.append(
                f"{f} 缺少量化参数 × 权重文件交叉校验(quant_model_description.json),"
                f"BF16 权重误带 --quantization ascend 会在运行时崩溃。"
                f"按 templates/ 对应角色模板补充交叉校验代码段"
            )
            continue
        # 逐文件内排序: 交叉校验段必须位于该文件 MODEL_ARGS 数组定义之后
        last_args_def = content.rfind("MODEL_ARGS=(")
        check_pos = content.find("HAS_QUANT_ARG")
        if last_args_def < 0 or check_pos < 0 or check_pos < last_args_def:
            problems.append(
                f"{f} 量化交叉校验段位于参数数组定义之前(HAS_QUANT_ARG 起始位置先于 MODEL_ARGS=() )"
                f"——扫描时数组展开为空,--quantization ascend 永远检测不到:"
                f"量化版权重每次启动必误报 WARN,非量化权重误带 --quantization 的防护同时失效。"
                f"修复: 将交叉校验段移动到参数数组定义之后、vllm serve 启动命令之前"
            )
    if problems:
        return _fail("; ".join(problems))
    _pass("各启动脚本含量化参数 × 权重文件交叉校验(且位于参数数组定义之后)")


def c16_kv_transfer_tp_dp_var(ctx):
    """1.16 PD 模板 kv-transfer-config 内 tp_size/dp_size 变量化(硬性)。

    根因: PD 模板 start_vllm_routeserver.sh 的 kv-transfer-config JSON 内
    kv_connector_extra_config.{prefill,decode}.{tp_size,dp_size} 描述各角色 vLLM
    引擎内部 KV cache 分片方式,必须等于该角色的 --tensor-parallel-size /
    --data-parallel-size。模板早期版本硬编码为 1,在 TP>1 或 DP>1 时触发 pydantic
    校验: KV transfer 'prefill' config has a conflicting tensor/data parallel
    size. Expected N, but got 1(模型权重加载前分钟级内秒级退出,非应用超时)。

    校验逻辑:
      a) 非 PD 形式直接跳过(该 JSON 仅 PD 模板存在);
      b) PD 形式必须存在 KV_TRANSFER_CONFIG 拼装行;
      c) 该行内 prefill/decode 的 tp_size 必须为 ${TP_SIZE} 变量引用;
         prefill dp_size 必须为 ${PREFILL_DP_SIZE}、decode dp_size 必须为
         ${DECODE_DP_SIZE} 变量引用(按官网 PD 脚本 kv_connector_extra_config
         推导,prefill DP=1,decode DP=节点数×卡数/TP),出现裸数字即 FAIL。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 形式,跳过 kv-transfer-config 变量化校验")
        return
    # 标准角色布局: prefill.sh 与 decode.sh 各含完整 KV_TRANSFER_CONFIG(两半区);
    # 定制统一脚本布局: start_vllm.sh 单脚本承载(原逻辑)
    targets = ["start_vllm.sh"] if ctx.get("is_unified") else ["start_vllm_prefill.sh", "start_vllm_decode.sh"]
    for f in targets:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            return _fail(f"{f} 不存在,无法校验 kv-transfer-config 变量化")
        content = _read(start)
        m = re.search(r'KV_TRANSFER_CONFIG="\{.*?kv_connector.*?\}"', content, re.S)
        if not m:
            return _fail(
                f"PD 形式 {f} 缺少 KV_TRANSFER_CONFIG 拼装行"
                f"(以 templates/start_vllm_prefill.sh / start_vllm_decode.sh 为准)"
            )
        line = m.group(0)
        # 合法: prefill/decode 的 tp_size 引用 ${TP_SIZE}(组内张量并行度);
        # prefill dp_size 引用 ${PREFILL_DP_SIZE},decode dp_size 引用 ${DECODE_DP_SIZE}
        # (按官网 PD 脚本推导:prefill DP=1,decode DP=节点数×卡数/TP,模板固定填入)。
        # bash 字符串中 JSON 字段名为转义引号 \",正则匹配可选反斜杠前缀。
        # prefill 段定义为 \"prefill\" 到 \"decode\" 之间的子串,避免 [^}]* 因 JSON 嵌套 }
        # 提前截断导致 tp_size 落在段外误判
        prefill_seg = re.search(r'\\"prefill\\":\s*\{(.*?)\\"decode\\"', line, re.S)
        prefill_text = prefill_seg.group(1) if prefill_seg else ""
        decode_seg = re.search(r'\\"decode\\":\s*\{(.*)', line, re.S)
        decode_text = decode_seg.group(1) if decode_seg else ""
        has_prefill_tp_var = '\\"tp_size\\": ${TP_SIZE}' in prefill_text
        has_prefill_dp_var = '\\"dp_size\\": ${PREFILL_DP_SIZE}' in prefill_text
        has_decode_tp_var = '\\"tp_size\\": ${TP_SIZE}' in decode_text
        has_decode_dp_var = '\\"dp_size\\": ${DECODE_DP_SIZE}' in decode_text
        # 裸数字(tp_size: 1 等)是模板硬编码遗留的明确错误信号
        has_raw_number = bool(re.search(r'\\"(tp_size|dp_size)\\":\s*\d+', line))
        if has_raw_number:
            return _fail(
                f"{f} kv-transfer-config 内 tp_size/dp_size 硬编码为裸数字"
                "(应为 ${TP_SIZE}/${PREFILL_DP_SIZE}/${DECODE_DP_SIZE} 变量)。"
                "TP>1 或 DP>1 时触发 pydantic 校验: KV transfer 'prefill' config has a "
                "conflicting tensor/data parallel size. Expected N, but got 1"
            )
        if not (has_prefill_tp_var and has_prefill_dp_var
                and has_decode_tp_var and has_decode_dp_var):
            return _fail(
                f"{f} kv-transfer-config 内 prefill/decode 的 tp_size/dp_size 未全部"
                "引用 ${TP_SIZE}/${PREFILL_DP_SIZE}/${DECODE_DP_SIZE} 变量"
                f"(prefill.tp_size={has_prefill_tp_var}, prefill.dp_size={has_prefill_dp_var}, "
                f"decode.tp_size={has_decode_tp_var}, decode.dp_size={has_decode_dp_var})"
            )
    _pass("kv-transfer-config 内 tp_size/dp_size 引用 ${TP_SIZE}/${PREFILL_DP_SIZE}/${DECODE_DP_SIZE} 变量(prefill/decode 逐脚本)")


def c17_flashcomm1_tp_match(ctx):
    """1.17 enable_flashcomm1 × TP_SIZE 通用交叉校验(TP=1 硬性 FAIL;TP>1 按模型文档携带不限制;所有部署形式覆盖)。

    根因(TP=1,硬性): vLLM 0.23.0 AscendConfig pydantic 校验强制 `enable_flashcomm1` 仅在
    tp_size > 1 时可用,TP=1 时 `Assertion failed, Flash Comm v1 is only supported
    when tp_size > 1.`,在 create_engine_config 阶段崩溃(模型权重加载前分钟级
    秒级退出)。该约束与部署形式无关(single/multi_node/pd 任何
    形式 TP=1 均崩),根因常为 agent 误把文档量化版示例(含量化版 enable_flashcomm1)
    当 BF16+TP=1 示例套用。

    TP>1 时不限制: enable_flashcomm1 官方语义=序列并行(SP)开关(additional_config
    定义"是否启用 SP MoE",SP MoE 标准三条件 TP>1 + --enable-expert-parallel +
    flashcomm1),950DT 文档单节点/多节点示例均携带,按模型文档官方推荐参数
    正常带入(优先按官网推荐参数走)。

    校验逻辑:
      a) TP=1 时,start_vllm.sh 全文(MODEL_ARGS/EXTRA_ARGS/PD_EXTRA_ARGS/
         --additional-config 任一来源)出现 enable_flashcomm1 即 FAIL;
      b) TP>1 时按文档携带,不限制(虽 PD 分离按 3.2 仍不带,但本检查仅校验
         TP=1 通用约束);
      c) 未提供 --tp-size 时跳过。
    """
    tp = ctx.get("tp_size")
    if tp is None:
        _pass("未提供 --tp-size,跳过 enable_flashcomm1 × TP 交叉校验")
        return
    if tp > 1:
        _pass(f"TP={tp}>1,enable_flashcomm1 按模型文档携带,不限制(本检查拦截 TP=1 崩溃)")
        return
    for f in ctx["start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        # 仅检测 enable_flashcomm1 实际启用(取值为 true),排除说明性注释/字符串
        # 匹配模式: enable_flashcomm1": true 或 enable_flashcomm1":true(JSON 内启用)
        # 不匹配: 注释行(# ...enable_flashcomm1...)或字符串说明
        enabled = bool(re.search(r'[\"\\]+enable_flashcomm1[\"\\]+\s*:\s*true', content))
        if enabled:
            return _fail(
                f"TP={tp} 时 {f} 启用 enable_flashcomm1: true(vLLM 0.23.0 强制 "
                "tp_size>1 才允许,TP=1 触发 pydantic 校验崩溃 "
                "`Assertion failed, Flash Comm v1 is only supported when tp_size > 1.`)。"
                "根因: 误把文档量化版示例的 enable_flashcomm1 套用到 TP=1 部署;"
                "修复: --additional-config 移除 enable_flashcomm1,仅留 enable_cpu_binding"
            )
    _pass(f"TP={tp} 时全部启动脚本未启用 enable_flashcomm1")


def c18_first_unit_not_worker_decode(ctx):
    """1.18 第一推理单元不能是 worker/decode(硬性,官网+ModelArts 平台约束)。

    核心规范(强制): 部署的第一推理单元(group 0 / unit_configs[0])不能出现
    worker 或 decode 启动的实例——ModelArts 在线服务所有请求都发送到 group 0,
    worker/decode 不具备接受请求功能。

    本检查扫描 start_vllm.sh 的角色判定逻辑,确保 VLLM_ROLE=worker 或
    VLLM_ROLE=decode 不被设为第一推理单元(通过脚本角色分支顺序推断)。
    实际请求体层校验由 huawei-cloud-modelarts-infer2-management skill 承接,
    本检查作为产物侧补充(产物脚本不含 unit_configs 顺序信息,仅做角色分支存在性校验)。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form not in ("multi_node", "pd"):
        _pass("非多机/PD 形式,跳过第一推理单元角色校验")
        return
    art_dir = ctx["artifact_dir"]
    if deploy_form == "multi_node":
        # 第一单元专用脚本存在性判定: master 单元 cmd 指向 start_vllm_master.sh
        if not os.path.isfile(os.path.join(art_dir, "start_vllm_master.sh")):
            return _fail("multi_node 形式缺少 start_vllm_master.sh(第一推理单元须为 master,cmd 按单元名指向专用脚本)")
        _pass("multi_node 形式第一推理单元为 master(start_vllm_master.sh 存在)")
    else:
        # pd 标准布局: 第一单元 cmd 指向 start_vllm_routeserver.sh;
        # 定制统一脚本布局: 统一 start_vllm.sh 须含 routeserver 角色分支(原逻辑)
        if ctx.get("is_unified"):
            start = os.path.join(art_dir, "start_vllm.sh")
            if not os.path.isfile(start) or "routeserver" not in _read(start).lower():
                return _fail("pd 定制统一脚本无 routeserver 角色分支(第一推理单元须为 routeserver)")
            _pass("pd 定制统一脚本第一推理单元为 routeserver")
        else:
            if not os.path.isfile(os.path.join(art_dir, "start_vllm_routeserver.sh")):
                return _fail("pd 形式缺少 start_vllm_routeserver.sh(第一推理单元须为 routeserver,cmd 按单元名指向专用脚本)")
            _pass("pd 形式第一推理单元为 routeserver(start_vllm_routeserver.sh 存在)")


def c19_pd_kv_port_range(ctx):
    """1.19 PD 分离 kv_port 范围校验(硬性,官网 F4 约束)。

    官网: Mooncake AscendDirectTransport 在 [20000, 20000 + npu_per_node × 1000)
    随机分配端口,kv_port 需避开此范围:
      8 卡 → kv_port ≥ 28000
      16 卡 → kv_port ≥ 36000
    kv_port 与 AscendDirectTransport 随机端口冲突会导致间歇性
    zmq.error.ZMQError: Address already in use。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 形式,跳过 kv_port 范围校验")
        return
    # 逐文件阈值校验: 标准布局 prefill.sh(36000)/decode.sh(36100) 各自校验;
    # 定制统一脚本布局: start_vllm.sh 单脚本承载(原逻辑)
    targets = ["start_vllm.sh"] if ctx.get("is_unified") else ["start_vllm_prefill.sh", "start_vllm_decode.sh"]
    tp = ctx.get("tp_size")
    for f in targets:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            return
        content = _read(start)
        m = re.search(r'KV_PORT="\$\{KV_PORT:-(\d+)\}"', content)
        if not m:
            _warn(f"PD 形式 {f} 未找到 KV_PORT 默认值,跳过范围校验")
            return
        kv_port = int(m.group(1))
        if tp is None:
            _warn("未提供 --tp-size,按 8 卡阈值 28000 校验")
            threshold = 28000
        else:
            threshold = 36000 if tp > 8 else 28000
        if kv_port < threshold:
            return _fail(
                f"PD 形式 {f} kv_port={kv_port} < {threshold}(官网约束: "
                f"{'16 卡' if tp and tp > 8 else '8 卡'} kv_port 需 ≥ {threshold} 避开 "
                f"AscendDirectTransport 随机端口 [20000, {20000 + (16 if tp and tp > 8 else 8) * 1000})"
            )
        # 推荐高段(实测: hostNetwork 下 pod 与节点其他进程共享端口空间,3xxxx 段曾出现
        # kv_port+13=36013 被带外进程占用,单 rank Mooncake 线程 ZMQ Address already in use
        # → 实例崩溃,且同配置对照实例成功——属带外间歇性冲突,高段可显著降低碰撞概率)
        if kv_port < 40000:
            _warn(f"PD 形式 {f} kv_port={kv_port} < 40000 推荐段——hostNetwork 下 pod 与节点"
                  f"其他进程共享端口空间,3xxxx 段实测发生过带外进程占用(kv_port+rank 被"
                  f"占用致 Mooncake 线程启动失败),推荐 ≥40000 高非常用段(prefill/decode 错开百位)")
    _pass(f"PD 形式各启动脚本 kv_port ≥ {threshold}(避开 AscendDirectTransport 随机端口)")


# ---------- 性能最优检查(软性) ----------


def c20_health_check_decode_probe_local(ctx):
    """1.20 health_check_decode.sh 探本地 /health(硬性,无 group master 解析)。

    PD 形式 decode 每节点独立暴露 API(文档 4P4D: D0-D3 各自 API),
    readiness 探针必须始终探本地 /health,禁止解析 group master 探远端。
    定制统一脚本布局保留原 VLLM_ROLE != decode 条件包裹逻辑(health_check.sh)。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 形式,跳过 decode 探本地校验")
        return
    if ctx.get("is_unified"):
        hc = os.path.join(ctx["artifact_dir"], "health_check.sh")
        if not os.path.isfile(hc):
            return
        content = _read(hc)
        if re.search(r'VLLM_ROLE.*!=.*decode', content) or re.search(r'VLLM_ROLE.*!= "decode"', content):
            _pass("health_check.sh(定制统一布局)decode 角色探本地 /health(含 VLLM_ROLE != decode 条件包裹)")
        else:
            _fail("health_check.sh(定制统一布局)decode 角色未探本地 /health(须含 VLLM_ROLE != decode 条件包裹,禁止探 group master)")
        return
    hc = os.path.join(ctx["artifact_dir"], "health_check_decode.sh")
    if not os.path.isfile(hc):
        return _fail("health_check_decode.sh 不存在,无法校验 decode 探本地")
    content = _read(hc)
    problems = []
    if "127.0.0.1" not in content:
        problems.append("缺本地探针目标 127.0.0.1")
    # 无 group master 解析: 禁止 server_list[0] 首 server(master)解析
    if re.search(r"server_list'\]\[0\]", content) or re.search(r"server_list\[0\]", content):
        problems.append("含 group 首 server(master)解析(decode 每节点独立 API,须始终探本地,禁止探 group master)")
    if problems:
        return _fail("health_check_decode.sh " + "; ".join(problems))
    _pass("health_check_decode.sh 始终探本地 /health(无 group master 解析)")


def c21_health_check_worker_process_match(ctx):
    """1.21 health 脚本 PP/DP worker 进程匹配(硬性,全部非 routeserver 探针脚本)。

    PP/DP worker(--headless)容器内无 vllm serve 独立进程,
    check_process() 必须额外匹配 vllm.v1.worker / base_worker.py。
    routeserver 探针脚本查 route-server 进程,豁免。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form not in ("multi_node", "pd"):
        _pass("非多机/PD 形式,跳过 worker 进程匹配校验")
        return
    problems = []
    for f in ctx["health_files"]:
        if f == "health_check_routeserver.sh":
            continue
        hc = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(hc):
            problems.append(f"{f} 不存在")
            continue
        content = _read(hc)
        if re.search(r'vllm\.v1\.worker', content) or re.search(r'base_worker\.py', content):
            _pass(f"{f} 含 PP/DP worker 进程匹配(vllm.v1.worker / base_worker.py)")
        else:
            problems.append(f"{f} check_process() 缺少 PP/DP worker 进程匹配(须含 pgrep -f vllm.v1.worker 或 base_worker.py)")
    if problems:
        return _fail("; ".join(problems))


def c22_health_check_decode_port_dp_rank(ctx):
    """1.22 health_check_decode.sh decode PORT 按 DP rank 推导(硬性)。

    decode 各节点独立 API 端口递增(D0=7100, D1=7101...),
    health_check_decode.sh 禁止硬编码 PORT=7100,须按 DP rank 推导。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 形式,跳过 decode PORT 推导校验")
        return
    hc_name = "health_check.sh" if ctx.get("is_unified") else "health_check_decode.sh"
    hc = os.path.join(ctx["artifact_dir"], hc_name)
    if not os.path.isfile(hc):
        return _fail(f"{hc_name} 不存在,无法校验 decode PORT 推导")
    content = _read(hc)
    if re.search(r'DECODE_START_PORT.*\+.*_dp_rank', content) or re.search(r'DECODE_START_PORT.*\+.*dp_rank', content, re.I):
        _pass(f"{hc_name} decode PORT 按 DP rank 推导(非硬编码 7100)")
    else:
        return _fail(f"{hc_name} decode PORT 未按 DP rank 推导(禁止硬编码 7100,须含 DECODE_START_PORT + DP_rank)")
    # 对称性校验(硬性): 探针脚本 rank 偏移分支必须有 DECODE_DP_SIZE>1 条件守护,与
    # start_vllm_decode.sh 的 DATA_PARALLEL_SIZE>1 守护对齐——实测 2P2D 独立引擎
    # (DECODE_DP_SIZE=1,全部实例监听 7100)部署中,health_check_decode.sh 无守护的
    # rank table 偏移使 group 2 index 1 实例探 7101(实际监听 7100),readiness
    # 永久失败、实例永不就绪;启动脚本与探针脚本的端口推导语义必须一致
    if not ctx.get("is_unified"):
        guarded = re.search(r'DECODE_DP_SIZE[^\n]*-gt\s*1[^\n]*GLOBAL_RANK_TABLE_FILE_PATH', content) or \
                  re.search(r'-gt\s*1[^\n]*GLOBAL_RANK_TABLE_FILE_PATH[^\n]*DECODE_DP_SIZE', content)
        if not guarded:
            return _fail(
                f"{hc_name} rank 偏移分支缺少 DECODE_DP_SIZE>1 条件守护——启动脚本"
                f"(PORT 偏移仅在 DATA_PARALLEL_SIZE>1 时启用)与探针脚本端口推导语义不一致;"
                f"独立引擎(DP=1)全部实例监听 7100,无守护偏移使 rank table 非首位实例"
                f"探 7100+index 不存在端口,readiness 永久失败。"
                f"修复: 偏移分支加 [ \"${DECODE_DP_SIZE}\" -gt 1 ] && 守护"
            )
    _pass(f"{hc_name} rank 偏移分支含 DECODE_DP_SIZE>1 守护(与启动脚本端口推导语义对称)")


def c23_pp_master_port_independent(ctx):
    """1.23 PP master_port 独立于 API port(硬性)。

    PP 分布式通信(distributed_init tcp://master:master_port)与
    API server(uvicorn bind --port)同端口会导致 uvicorn bind 失败。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 形式,跳过 PP master_port 校验")
        return
    for f in ctx["start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        has_pp = re.search(r'pipeline.parallel.size.*[1-9]', content, re.I)
        if not has_pp:
            continue
        master_port_var = re.search(r'--master-port\s+"\$\{(\w+)"', content)
        port_var = re.search(r'--port\s+"\$\{(\w+)"', content)
        if not master_port_var or not port_var:
            _warn(f"{f} 未找到 --master-port 或 --port 变量,跳过校验")
            return
        if master_port_var.group(1) == port_var.group(1):
            return _fail(f"{f} PP --master-port 与 --port 同变量({master_port_var.group(1)}),须独立(如 VLLM_MASTER_PORT=29500)")
        _pass(f"{f} PP --master-port({master_port_var.group(1)})与 --port({port_var.group(1)})独立")
        return
    _pass("PD 形式无 PP 多节点,跳过 master_port 校验")


def c24_health_check_multi_node_worker_probe_master(ctx):
    """1.24 health_check_worker.sh 探针目标探 master(硬性)。

    multi_node 形态 master/worker 实例均不注入 VLLM_ROLE,
    worker(--headless)不监听 API,readiness 必须经 rank table group 0 首 server
    解析探 master /health;health_check_worker.sh 须含 group 0 首 server 解析 +
    PORT=8080,且全文无 VLLM_ROLE 条件。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "multi_node":
        _pass("非 multi_node 形式,跳过 worker 探针目标校验")
        return
    hc = os.path.join(ctx["artifact_dir"], "health_check_worker.sh")
    if not os.path.isfile(hc):
        return _fail("health_check_worker.sh 不存在,无法校验 worker 探针目标")
    content = _read(hc)
    problems = []
    if "server_group_list" not in content or "server_list" not in content or "[0]" not in content:
        problems.append("缺 rank table group 0 首 server 解析(worker --headless 不监听 API,须探 master /health)")
    if not re.search(r'PORT=8080', content):
        problems.append("缺 PORT=8080(worker 探 master 须用 master 的 API port,非本地 PORT)")
    if "VLLM_ROLE" in content:
        problems.append("全文含 VLLM_ROLE(multi_node 形态不注入 VLLM_ROLE,禁 VLLM_ROLE 条件)")
    if problems:
        return _fail("health_check_worker.sh " + "; ".join(problems))
    _pass("health_check_worker.sh 含 group 0 首 server 解析 + PORT=8080,全文无 VLLM_ROLE 条件")


def c25_multi_node_dp_start_rank_dynamic(ctx):
    """1.25 DP_START_RANK 动态推导(硬性,multi_node 与 pd 单引擎多 DP 均适用)。

    ModelArts 不按实例注入 DP_START_RANK envs,默认 0 会使多实例全部以 engine
    rank 0 启动,与 master 冲突:vLLM 报 "HELLO message from remote engine 0,
    expected it to be local",worker 5 分钟超时 "Did not receive response from
    front-end process"。
      - multi_node: 经 get_master_ip.py --dp-rank/--dp-size 动态推导;
      - pd(单引擎跨实例 DP,DP>1 仅 MoE): prefill/decode 须从 rank table group 1/2
        内按 POD_IP 索引推导(禁全局索引 --dp-rank,PD rank table 含 3 个 group)。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form == "multi_node":
        problems = []
        for f in ("start_vllm_master.sh", "start_vllm_worker.sh"):
            start = os.path.join(ctx["artifact_dir"], f)
            if not os.path.isfile(start):
                problems.append(f"{f} 不存在")
                continue
            content = _read(start)
            has_dp_rank = re.search(r'get_master_ip\.py["\s]*--dp-rank', content)
            has_dp_size = re.search(r'get_master_ip\.py["\s]*--dp-size', content)
            if not has_dp_rank:
                problems.append(
                    f"{f} DP_START_RANK 未动态推导(missing get_master_ip.py --dp-rank),"
                    "ModelArts multi_node 不注入 DP_START_RANK envs,"
                    "硬编码 0 会导致 worker 也启动 engine rank 0,与 master 冲突,"
                    "vLLM 报 'HELLO message from remote engine 0, expected it to be local'"
                )
            elif not has_dp_size:
                problems.append(
                    f"{f} DATA_PARALLEL_SIZE 未动态推导(missing get_master_ip.py --dp-size),"
                    "ModelArts multi_node 不注入 DP_SIZE envs,硬编码不符会致跨节点通信失败"
                )
        if problems:
            return _fail("; ".join(problems))
        _pass("start_vllm_master.sh / start_vllm_worker.sh DP_START_RANK/DP_SIZE 从 rank table 动态推导(--dp-rank/--dp-size)")
        return
    if deploy_form != "pd" or (ctx.get("dp_size") or 1) <= 1:
        _pass(f"非 multi_node/pd 单引擎多 DP 场景({deploy_form}, DP={ctx.get('dp_size')}),跳过 DP_START_RANK 动态推导校验")
        return
    problems = []
    for f, group_idx in (("start_vllm_prefill.sh", 1), ("start_vllm_decode.sh", 2)):
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            problems.append(f"{f} 不存在")
            continue
        content = _read(start)
        if not re.search(rf"server_group_list'\]\[{group_idx}\]\['server_list'\]", content):
            problems.append(
                f"{f} DP_START_RANK 未从 rank table group {group_idx} 内按 POD_IP 索引推导,"
                "平台不按实例注入 DP_START_RANK envs,默认 0 会使多实例全部以 engine rank 0 启动,"
                "与组内 master 冲突握手超时;须取 group 内 server_list 索引(禁全局索引 --dp-rank,"
                "PD rank table 含 3 个 group)"
            )
    if problems:
        return _fail("; ".join(problems))
    _pass("pd 单引擎多 DP: prefill/decode DP_START_RANK 从 rank table group 1/2 内按 POD_IP 索引推导")


def c26_pd_model_args_constraints(ctx):
    """1.26 PD 分离 MODEL_ARGS 填充约束(硬性 FAIL + 文档背书降级 WARN)。

    PD 分离下 prefill/decode 是两个独立 vLLM 实例,禁止照搬模型文档单节点示例
    的单引擎内优化参数。两条约束(SKILL.md 3.2 共同要点):
      ① --speculative-config 禁止(MTP 投机解码 → CUDAGraph 捕获阶段
         `RuntimeError: src size vs slice size` 崩溃);
      ② --additional-config 不带 enable_flashcomm1 仅留 {"enable_cpu_binding":true}
         (enable_flashcomm1 是序列并行(SP)开关/单引擎内 SP MoE 优化,PD 分离
         prefill/decode 独立实例未经文档验证)。

    ⚠️ 文档背书降级(GLM-5.2/5.3 A3 2P2D 实测复盘,强制):
    单次实测事件不得泛化为与目标模型当前官方文档正面冲突的平台级硬禁——实测
    vllm-ascend GLM-5.2&5.3 页 A3 PD 参考配置自身携带 --speculative-config
    (MTP 1/5 token,config 内含 enforce_eager:true 即官方对该崩溃的缓解)与
    prefill enable_flashcomm1: true,旧 H26 无豁免通道造成死锁(按文档写→禁止
    上传;按 skill 写→违背文档,用户被迫人工豁免)。故本检查两级判定:
      目标模型文档 PD 示例携带该参数(--doc-params 含对应键,即 H11 已核验
      文档背书)→ 降级 WARN 披露风险,由用户裁决携带;
      文档未携带 → 保持硬性 FAIL(此时携带即无依据照搬单引擎优化)。

    H17 仅校验 enable_flashcomm1 × TP=1 通用约束,本检查补充 PD 形式 TP>1 的
    PD 专属约束。--compilation-config 的 cudagraph_capture_sizes 非强制
    (已验证不带也成功),不纳入本检查。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 PD 形式,跳过 PD MODEL_ARGS 填充约束校验")
        return
    doc_params = ctx.get("doc_params") or {}
    mtp_doc_backed = "--speculative-config" in doc_params
    addcfg_doc_backed = "--additional-config" in doc_params
    targets = ["start_vllm.sh"] if ctx.get("is_unified") else ["start_vllm_prefill.sh", "start_vllm_decode.sh"]
    for f in targets:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            return _fail(f"{f} 不存在,无法校验 PD MODEL_ARGS 填充约束")
        content = _read(start)
        # 检测实际启用须剥离注释行——旧正则要求参数前带引号,MODEL_ARGS 数组行首
        # 格式(`    --speculative-config '{...}'`)匹配不到,曾致想拦的漏检
        code_only = "\n".join(
            ln for ln in content.splitlines() if not ln.lstrip().startswith("#")
        )
        # ① --speculative-config(文档背书时降级 WARN,由用户裁决携带)
        has_speculative = bool(re.search(r'(?<![\w/])-{2}speculative-config\b', code_only))
        if has_speculative and not mtp_doc_backed:
            return _fail(
                f"PD 形式 {f} 含 --speculative-config(MTP 投机解码),"
                f"PD 分离 prefill/decode 独立实例照搬单节点 MTP 优化 → CUDAGraph 捕获阶段 "
                f"`RuntimeError: src size vs slice size` 崩溃。"
                f"修复: 移除 --speculative-config(Single 形式才允许 MTP;"
                f"目标模型文档 PD 示例携带时经 --doc-params 声明该键即降级 WARN 由用户裁决)"
            )
        if has_speculative and mtp_doc_backed:
            _warn(
                f"PD 形式 {f} 含 --speculative-config——目标模型文档 PD 示例携带该参数"
                f"(文档背书,--doc-params 已声明),降级披露: 存在 CUDAGraph 捕获崩溃历史风险"
                f"(文档示例以 config 内 enforce_eager:true 缓解),由用户裁决携带;"
                f"运行期若现 `src size vs slice size` 反复重启,优先回滚该参数"
            )
        # ② --additional-config 不带 enable_flashcomm1(文档背书时降级 WARN)
        has_flashcomm_enabled = bool(re.search(r'[\"\\]+enable_flashcomm1[\"\\]+\s*:\s*true', content))
        if has_flashcomm_enabled and not addcfg_doc_backed:
            return _fail(
                f"PD 形式 {f} 启用 enable_flashcomm1: true,"
                f"enable_flashcomm1 是序列并行(SP)开关(单引擎内 SP MoE 优化),"
                f"PD 分离 prefill/decode 独立实例"
                f"未经文档验证(即使 TP>1 也应禁用,与 H17 TP=1 通用约束互补)。"
                f"修复: --additional-config 移除 enable_flashcomm1,仅留 {{\"enable_cpu_binding\":true}}"
                f"(目标模型文档 PD 示例携带时经 --doc-params 声明 --additional-config 即降级 WARN)"
            )
        if has_flashcomm_enabled and addcfg_doc_backed:
            _warn(
                f"PD 形式 {f} 启用 enable_flashcomm1: true——目标模型文档携带该参数"
                f"(文档背书,--doc-params 已声明 --additional-config),降级披露: "
                f"PD 独立实例下属单引擎 SP 优化未经历史验证,由用户裁决携带"
            )
    _pass("PD 形式 MODEL_ARGS 两约束通过(无 speculative-config/enable_flashcomm1,或均属文档背书降级 WARN 披露)")


def c27_tp8_hybrid_attn_enforce_eager(ctx):
    """1.27 TP≥8 + 混合注意力架构 → enforce-eager(硬性,违反=CUDAGraph 捕获 shape 不匹配崩溃)。

    根因: vllm-ascend 0.23.0 npugraph CUDAGraph 捕获阶段对混合注意力架构
    (Qwen3.8-27B/Qwen3.5-27B 等 Qwen3_5ForConditionalGeneration,64 层中
    full_attention 与 linear_attention 交替)在 TP≥8 切分时,不论
    cudagraph_capture_sizes 取何值(33 元素/默认/2 元素)都触发
    `RuntimeError: expected src to have a size equal to the slice of self.
    src size = [B, 5120], slice size = [B/TP, 5120]`(B/TP=切片大小)。
    文档 4 个示例 TP 最大只到 4(无 TP≥8 示例),通用条款"cudagraph_capture_sizes
    在 TP>1 时 ≤2 元素"是必要但不充分条件(TP=8 即使遵守仍崩)。

    混合注意力架构判定信号(优先级):
      a) --doc-params 含 architectures 字段含 Qwen3_5ForConditionalGeneration;
      b) --model-doc-url 含 Qwen3.8/Qwen3.5(代理信号);
      c) --num-attention-heads=24 且无其他架构信号时保守不触发(避免误判)。

    校验逻辑:
      a) 未提供 --tp-size 或 TP<8 时跳过;
      b) 模型非混合注意力架构时跳过;
      c) TP≥8 + 混合注意力架构:start_vllm.sh 含 --enforce-eager 且不含
         --compilation-config(任一不满足 FAIL)。
    """
    tp = ctx.get("tp_size")
    if tp is None or tp < 8:
        _pass(f"TP={tp}(未提供或 <8),跳过 TP≥8 + 混合注意力架构 enforce-eager 校验")
        return
    if not _is_hybrid_mamba_model(ctx):
        _pass(f"TP={tp} 但模型非混合注意力架构(无 Qwen3_5 信号),跳过 enforce-eager 校验")
        return
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        # --enforce-eager 必须存在(检测实际启用,排除注释行)
        has_enforce_eager = bool(re.search(r'(?m)^\s*--enforce-eager\b', content))
        # --compilation-config 必须不存在(检测实际启用,排除注释行)
        has_compilation_config = bool(re.search(r'(?m)^\s*--compilation-config\b', content))
        if not has_enforce_eager:
            return _fail(
                f"TP={tp} + 混合注意力架构(Qwen3_5)但 {f} 缺 --enforce-eager,"
                "vllm-ascend 0.23.0 npugraph CUDAGraph 捕获阶段对混合注意力架构在 TP≥8 切分时"
                "不论 cudagraph_capture_sizes 取何值都触发 `RuntimeError: expected src to "
                "have a size equal to the slice of self. src size = [B, 5120], slice "
                "size = [B/TP, 5120]`。修复: MODEL_ARGS 加 --enforce-eager 跳过 CUDAGraph "
                "捕获,同时移除 --compilation-config(enforce-eager 下不需要),保留 "
                "--speculative-config MTP(enforce-eager 下 MTP 功能正常)。"
                "详见 references/troubleshooting.md TP≥8 条目"
            )
        if has_compilation_config:
            return _fail(
                f"TP={tp} + 混合注意力架构(Qwen3_5)且已带 --enforce-eager,但 {f} "
                "仍含 --compilation-config。enforce-eager 跳过 CUDAGraph 捕获, "
                "--compilation-config 不需要且可能干扰。修复: 移除 --compilation-config"
            )
    _pass(f"TP={tp} + 混合注意力架构,各启动脚本含 --enforce-eager 且无 --compilation-config")


def s01_doc_params_soft(ctx):
    """2.1 模型文档性能参数齐全度(软性)。

    JSON 值匹配采用规范化比较(与 c11 一致),避免字面空格/引号差异误判。
    """
    doc_params = ctx.get("doc_params") or {}
    if not doc_params:
        _warn("未提供 --doc-params,无法对照模型文档性能参数。建议传入模型文档推荐的参数清单")
        return
    missing = []
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        for k, v in doc_params.items():
            if not k.startswith("--"):
                continue   # 元字段(_topology 等)不参与内容比对(c11 同口径)
            if k not in content:
                missing.append(f"{k}={v}")
                continue
            if not (isinstance(v, str) and v):
                continue
            if v.lstrip().startswith(("{", "[")):
                script_values = _extract_script_json_values(content, k)
                normalized_v = _normalize_json_value(v)
                if normalized_v not in script_values:
                    missing.append(f"{k}={v}")
            elif v not in content:
                missing.append(f"{k}={v}")
    if missing:
        _warn(f"模型文档推荐参数未在启动脚本中发现(可能通过 EXTRA_ARGS/PD_EXTRA_ARGS 注入,"
              f"或需要补充): {', '.join(missing)}。对照模型文档核对是否为文档要求项")
    else:
        _pass("模型文档性能参数已全部内联到各启动脚本")


def s02_ascend_env(ctx):
    """2.2 昇腾环境变量(软性)。"""
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        common = ["PYTORCH_NPU_ALLOC_CONF", "HCCL_BUFFSIZE", "OMP_PROC_BIND"]
        missing = [e for e in common if e not in content]
        if missing:
            _warn(f"常见昇腾环境变量未在 {f} 中发现: {', '.join(missing)}"
                  f"(以模型文档为准,文档未要求可不加)")
        else:
            _pass(f"{f} 常见昇腾环境变量已设置(PYTORCH_NPU_ALLOC_CONF/HCCL_BUFFSIZE/OMP_PROC_BIND)")


def s03_tp_dp_match(ctx):
    """2.3 TP/DP 与资源规格匹配(软性)。"""
    tp = ctx.get("tp_size")
    dp = ctx.get("dp_size")
    if tp is None and dp is None:
        _warn("未提供 --tp-size/--dp-size,跳过 TP/DP 匹配检查(建议提供)")
        return
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        if tp is not None:
            # 同时匹配 TP_SIZE 和 TENSOR_PARALLEL_SIZE 两种变量名
            m = re.search(r'(?:TP_SIZE|TENSOR_PARALLEL_SIZE)="\$\{(?:TP_SIZE|TENSOR_PARALLEL_SIZE):-(\d+)\}"', content)
            if m and int(m.group(1)) != tp:
                _warn(f"{f} 默认 TP={m.group(1)} != 期望 {tp}(部署时可用环境变量覆盖)")
            elif m:
                _pass(f"{f} TP 默认值 = {tp}")
        if dp is not None:
            m = re.search(r'DATA_PARALLEL_SIZE="\$\{DATA_PARALLEL_SIZE:-(\d+)\}"', content)
            if m:
                _pass(f"{f} DATA_PARALLEL_SIZE 默认值 = {m.group(1)}(模板按方案固定填入)")
            elif 'DATA_PARALLEL_SIZE' not in content:
                _warn(f"{f} 期望 DP={dp},但脚本未发现 DATA_PARALLEL_SIZE 变量,核对 DATA_PARALLEL_SIZE 来源")


def s04_deploy_config_advice(ctx):
    """2.4 部署配置建议(软性,非脚本内容)。"""
    deploy_form = ctx["deploy_form"]
    advice = []
    if deploy_form in ("multi_node", "pd"):
        advice.append("部署时配置超节点亲和组实例数=N(实例数: 跨节点子场景 N=跨节点数,单节点多实例子场景 N=实例数)")
    if deploy_form == "pd":
        advice.append("标准 pd 形态 3 个推理单元无需注入任何 envs(角色由 cmd 指向 start_vllm_<role>.sh 区分,PORT 已在脚本内按角色内置默认值 routeserver=8080/prefill=8080/decode=7100);定制统一脚本场景经 --role-extra-json 逐单元覆盖 cmd 与 envs")
    if advice:
        _warn("部署配置建议: " + "; ".join(advice) + "(按 SKILL.md 4.4 核对)")


def c28_moe_hccl_buffsize_budget(ctx):
    """1.28 MoE 模型 HCCL_BUFFSIZE 通信窗口预算(硬性)。

    plog 实测(GLM-5.3 950DT TP8/PP2/EP8 warmup 报 errno 561002
    "HCCL_BUFFSIZE_EP is too SMALL"):MoE dispatch 算子通信窗口校验
    NEEDED_HCCL_BUFFSIZE = ((maxBs × tokenNeedSizeDispatch × ep × localExperts)
                          + (maxBs × tokenNeedSizeCombine × (k + sharedExperts))) × 2 + ep×1024,
    actual = 2 × HCCL_BUFFSIZE(实测 NEEDED=2415MB > 1200×2=2400MB → tiling 失败)。
    maxBs 与 tokenNeedSize 是引擎 warmup 前运行时推导(实测 maxBs=375 < max_num_seqs=500,
    tokenNeedSizeDispatch≈h×2×1.05、tokenNeedSizeCombine=h×2),故按 max_num_seqs 作
    maxBs 上界 + h×2 字节近似估保守上界。估算公式近似偏小(GLM-5.3 950DT PD prefill
    TP1/PCP8/PP2/EP8 估算 3255MB: HCCL_BUFFSIZE=1628(actual=3256MB ≥ 估算)运行期
    实测仍崩 561002,2048(actual=4096MB)通过——实际需求 ∈ (3256, 4096]),故
    FAIL 阈值取估算 × 1.25 安全系数(4069MB: 1628 FAIL/2048 PASS 与双实测点吻合),
    actual < 估算×1.25 即 FAIL 阻断上传(warmup 阶段 MoE dispatch tiling 报
    errno 561002 是确定性崩溃);--moe-config 传 {"plog_verified": true}
    表示 HCCL_BUFFSIZE 为 plog 实测调优值,跳过硬性拦截。
    """
    cfg = ctx.get("moe_config") or {}
    if not cfg:
        _pass("未提供 --moe-config,跳过 MoE HCCL_BUFFSIZE 估算(非 MoE 模型可不提供)")
        return
    missing = [k_ for k_ in ("hidden_size", "n_routed_experts", "num_experts_per_tok") if k_ not in cfg]
    if missing:
        _warn(f"--moe-config 缺少必需键: {', '.join(missing)}(hidden_size/n_routed_experts/num_experts_per_tok),跳过估算")
        return
    baseline = None   # (buff, max_bs) 首脚本取基线,跨脚本值须一致
    for f in ctx["vllm_start_files"]:
        start = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(start):
            continue
        content = _read(start)
        mb = re.search(r'HCCL_BUFFSIZE="\$\{HCCL_BUFFSIZE:-(\d+)\}"', content)
        ms = re.search(r'MAX_NUM_SEQS="\$\{MAX_NUM_SEQS:-(\d+)\}"', content)
        if not mb or not ms:
            _warn(f"{f} 未找到 HCCL_BUFFSIZE/MAX_NUM_SEQS 变量定义,跳过 MoE 估算")
            return
        buff, max_bs = int(mb.group(1)), int(ms.group(1))
        if baseline is None:
            baseline = (buff, max_bs)
        elif (buff, max_bs) != baseline:
            # PD 形态 prefill/decode 按模型文档
            # 各自取不同值(文档示例 prefill 512/decode 1024),跨脚本取值不一致是文档
            # 常态而非错误;降级 WARN 并继续逐文件独立预算校验(逐文件 actual ≥ 估算×1.25
            # 才是硬门槛),旧版直接 FAIL 会误杀按文档取值的多角色产物
            _warn(f"{f} HCCL_BUFFSIZE/MAX_NUM_SEQS({buff}/{max_bs}) 与首脚本({baseline[0]}/{baseline[1]})"
                  f"不一致——PD 形态 prefill/decode 按模型文档可各自取值,已切换为逐文件独立预算校验")
        tp = ctx.get("tp_size")
        mt = re.search(r'(?:TP_SIZE|TENSOR_PARALLEL_SIZE)="\$\{(?:TP_SIZE|TENSOR_PARALLEL_SIZE):-(\d+)\}"', content)
        if tp is None and mt:
            tp = int(mt.group(1))
        h = int(cfg["hidden_size"])
        experts_total = int(cfg["n_routed_experts"])
        k = int(cfg["num_experts_per_tok"])
        shared = int(cfg.get("n_shared_experts", 0))
        ep = tp if tp else 1
        local_experts = -(-experts_total // ep)
        token_dispatch = int(h * 2 * 1.05)
        token_combine = h * 2
        needed_mb = (2 * max_bs * (token_dispatch * ep * local_experts + token_combine * (k + shared))
                     + ep * 1024) / 1024 / 1024
        actual_mb = buff * 2
        required_mb = needed_mb * 1.25
        if actual_mb < required_mb:
            if cfg.get("plog_verified"):
                return _pass(f"HCCL_BUFFSIZE={buff} 标记 plog_verified(实测调优值),跳过硬性拦截"
                             f"(actual={actual_mb}MB < 估算×1.25 {required_mb:.0f}MB,按 plog 实测为准)")
            return _fail(f"{f} HCCL_BUFFSIZE={buff}(actual={actual_mb}MB) < MoE dispatch 通信窗口估算需求 "
                         f"{needed_mb:.0f}MB × 1.25 安全系数 = {required_mb:.0f}MB"
                         f"(maxBs 按 max_num_seqs={max_bs} 上界,h={h},EP={ep},"
                         f"localExperts={local_experts},k={k})——warmup 阶段 MoE dispatch 算子 tiling 报 "
                         f"errno 561002 确定性崩溃(实测 GLM-5.3 950DT PD prefill TP1/PCP8/PP2/EP8: "
                         f"估算 3255MB 时 1628 贴线值运行期仍崩,2048 通过,公式近似偏小故取 ×1.25)。"
                         f"修复: HCCL_BUFFSIZE ≥ {int(required_mb / 2) + 1} 起步后重跑自检;"
                         f"若为 plog 实测调优值,--moe-config 传 {{\"plog_verified\": true}} 跳过"
                         f"(见 references/troubleshooting.md)")
    if baseline:
        _pass(f"各启动脚本 HCCL_BUFFSIZE={baseline[0]}(actual={baseline[0]*2}MB) ≥ MoE dispatch 估算需求×1.25(逐文件独立预算校验)")


def c29_routeserver_config_generation(ctx):
    """1.29 PD RouteServer 配置生成正确性(硬性)。

    routeserver 角色由 RouteServer 镜像承载(镜像内 config_generator 生成 route-server.yaml)
    的调用参数错配即启动失败/路由错误,须逐项静态校验:
      a) config_generator 调用含 --mode singleton(单实例,与 routeserver count=1 对等)/
         --infer-mode PD(与部署形态一致)/--infer-module-version pipeline(官方
         deploy 默认引擎)/--port "${ROUTESERVER_PORT}"(service port 沿用 8080 网关映射)/
         --prefills/--decodes,且 --prefills/--decodes 值须变量化引用 ${...}
         (hosts 由 rank table/envs 兜底推导,禁硬编码 IP);
      b) 含 ENV_ROUTE_SERVER_CONFIG_PATH 导出(route-server 按该路径加载
         config/route-server.yaml);
      c) 含 routeserver 整目录复制到 /tmp 与 pipelines/metrics_config 复制进
         config 目录的步骤(容器 /home/ma-user/code 为只读挂载,直接写配置必失败)。
    防再犯自检:
      R1 产物无 load_balance_proxy 残留(toy proxy 已整包替换,防旧脚本回归);
      R2 启动脚本以镜像启动 RouteServer(exec 镜像内 route-server),不得回归旧二进制制品;
      R3 routeserver 探针 readiness 为 HTTP 探针且 URL 含 /internal/worker/readiness
         (RouteServer 判定 prefill≥1 且 decode≥1);
      R4 产物目录不含 routeserver/ 二进制制品(二进制改由镜像提供)。
    非 pd 形式跳过。
    """
    deploy_form = ctx["deploy_form"]
    if deploy_form != "pd":
        _pass("非 pd 形式,跳过 RouteServer 配置生成正确性校验")
        return
    art_dir = ctx["artifact_dir"]
    # 目标重定位: 标准布局 routeserver 专用脚本承载 RouteServer 编排;定制统一脚本布局沿用 start_vllm.sh
    routeserver_start_name = "start_vllm.sh" if ctx.get("is_unified") else "start_vllm_routeserver.sh"
    routeserver_health_name = "health_check.sh" if ctx.get("is_unified") else "health_check_routeserver.sh"
    start = os.path.join(art_dir, routeserver_start_name)
    if not os.path.isfile(start):
        return _fail(f"{routeserver_start_name} 不存在,无法校验 RouteServer 配置生成")
    content = _read(start)
    problems = []
    # config_generator 调用参数([ =] 兼容空格与 = 两种赋值形式)
    for pattern, msg in [
        (r'--mode[ =]+singleton', "config_generator 未传 --mode singleton(单实例,与 routeserver count=1 对等)"),
        (r'--infer-mode[ =]+PD\b', "config_generator 未传 --infer-mode PD(与部署形态一致)"),
        (r'--infer-module-version[ =]+pipeline\b', "config_generator 未传 --infer-module-version pipeline(官方 deploy 默认引擎)"),
        (r'--port[ =]+"\$\{ROUTESERVER_PORT\}"', 'config_generator --port 未变量化引用 "${ROUTESERVER_PORT}"(service port 须沿用 8080 网关映射)'),
        (r'--prefills[ =]+"?\$\{', "--prefills 值未变量化引用 ${...}(禁硬编码 IP,hosts 由 rank table/envs 推导)"),
        (r'--decodes[ =]+"?\$\{', "--decodes 值未变量化引用 ${...}(禁硬编码 IP,hosts 由 rank table/envs 推导)"),
        (r'PREFILL_DP_SIZE', "routeserver 缺 PREFILL_DP_SIZE 模式推导(prefill master 集合按模式区分: 默认 1=独立引擎全部实例均为 master 接受请求(官网 PD 外部 DP 语义),>1=单引擎跨实例 DP 仅组内首实例为 head master,其余 headless worker 不接受请求)"),
    ]:
        if not re.search(pattern, content):
            problems.append(msg)
    if "ENV_ROUTE_SERVER_CONFIG_PATH" not in content:
        problems.append("缺 ENV_ROUTE_SERVER_CONFIG_PATH 导出(route-server 按该路径加载 config/route-server.yaml)")
    # RouteServer 二进制/模板来自镜像: 须 exec 镜像内 route-server,且不得回归旧二进制制品
    if not re.search(r'exec\s+["]?\$\{?RS_BIN', content):
        problems.append("start_vllm_routeserver.sh 未 exec 镜像内 route-server(镜像启动缺失)")
    if "route-server-linux-" in content or "config_generator-linux-" in content:
        problems.append("start_vllm_routeserver.sh 仍引用旧二进制(route-server-linux-/config_generator-linux-),须改为镜像启动")
    if "metrics_config" not in content:
        problems.append("缺 metrics_config 复制进 config 目录步骤(指标调度启用时按镜像内配置选用)")
    # R1: 产物无 load_balance_proxy 残留(全量文本文件扫描,防旧 toy proxy 脚本回归)
    residue = []
    for root, _, files in os.walk(art_dir):
        for f in files:
            if f.endswith((".sh", ".py", ".yaml", ".yml")):
                p = os.path.join(root, f)
                try:
                    if "load_balance_proxy" in _read(p):
                        residue.append(os.path.relpath(p, art_dir))
                except OSError:
                    pass
    if residue:
        problems.append(f"产物残留 load_balance_proxy 引用: {', '.join(residue)}(toy proxy 已替换为 RouteServer,防旧脚本回归)")
    # R3: routeserver 探针脚本 readiness 为 HTTP 探针(URL 含 /internal/worker/readiness)
    # 标准布局为 health_check_routeserver.sh;定制统一脚本布局为 health_check.sh(原逻辑)
    hc = os.path.join(art_dir, routeserver_health_name)
    if not os.path.isfile(hc):
        problems.append(f"{routeserver_health_name} 不存在,无法校验 routeserver readiness 探针")
    else:
        hc_content = _read(hc)
        if not re.search(r'curl[^\n]*/internal/worker/readiness', hc_content):
            problems.append(f"{routeserver_health_name} readiness 须为 HTTP 探针且 URL 含 /internal/worker/readiness"
                            "(RouteServer 判定 prefill≥1 且 decode≥1 就绪,非进程探针)")
    # RouteServer 二进制不再随产物分发: 产物目录不应存在 routeserver/ 二进制制品
    _rs_residue = []
    for _r, _d, _files in os.walk(art_dir):
        for _f in _files:
            if _f.startswith(("route-server-linux-", "config_generator-linux-")):
                _rs_residue.append(os.path.relpath(os.path.join(_r, _f), art_dir))
    if _rs_residue:
        problems.append(f"产物仍含 RouteServer 二进制制品: {', '.join(_rs_residue)}(已改为镜像提供,应从产物移除)")
    if problems:
        return _fail("PD RouteServer 配置生成校验未通过: " + "; ".join(problems))
    _pass('RouteServer 配置生成正确(镜像启动/singleton/PD/pipeline/--port "${ROUTESERVER_PORT}" 变量化 '
          "+ ENV_ROUTE_SERVER_CONFIG_PATH 导出 + 无二进制制品 + 无 load_balance_proxy 残留)")


def c30_dp_args_conditional_wrap(ctx):
    """1.30 DP 五参数条件包裹(硬性,违反=vLLM 0.32.0 DP=1 启动即崩)。

    根因: vLLM 0.32.0 EngineArgs 对 `--data-parallel-start-rank is not None and
    not headless` 推断 hybrid LB 模式,data_parallel_size_local=1 时自动切
    external LB,而 ParallelConfig 校验 external LB 要求 data_parallel_size>1 →
    DP=1 时 pydantic 崩溃 `data_parallel_external_lb can only be set when
    data_parallel_size > 1`(权重加载前秒级退出)。≤0.23.0 用 truthy 判断
    (`if start_rank and ...`),start-rank 0 为 falsy 恰好不触发,旧模板
    "DP=1 也无条件传 DP 参数"因此侥幸可用;0.32.0 改为 `is not None` 后传即崩。
    vLLM 官方 data_parallel_deployment 指导: 单引擎独立实例不传任何
    --data-parallel-* 参数(external DP CLI 仅多 rank/hybrid/external 部署使用)。

    校验逻辑: 逐 vllm 承载脚本扫描 --data-parallel-size/--data-parallel-size-local/
    --data-parallel-start-rank/--data-parallel-address/--data-parallel-rpc-port
    五参数(注释行天然不命中,行首即 -- 的 exec 续行/数组元素行才命中):
      a) 出现在 DP_ARGS 数组块之外(裸 exec 续行)→ FAIL;
      b) 所在 DP_ARGS 块前 12 行内无 DATA_PARALLEL_SIZE -gt 1 条件守护 → FAIL;
      c) 五参数完全不出现(single 形态/定制产物)→ PASS。
    """
    dp_args_pat = re.compile(r'(?m)^\s*--data-parallel-(size|size-local|start-rank|address|rpc-port)\b')
    problems = []
    for f in ctx["vllm_start_files"]:
        path = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(path):
            continue
        lines = _read(path).split("\n")
        in_block = False
        block_guarded = False
        block_has_dp = False
        for i, line in enumerate(lines):
            if re.match(r'\s*DP_ARGS=\(', line):
                in_block = True
                lookback = "\n".join(lines[max(0, i - 12):i])
                block_guarded = "DATA_PARALLEL_SIZE" in lookback and "-gt 1" in lookback
                block_has_dp = False
                continue
            if in_block:
                if re.match(r'^\s*\)', line):
                    if block_has_dp and not block_guarded:
                        problems.append(f"{f}: DP_ARGS 块含 DP 参数但缺少 DATA_PARALLEL_SIZE -gt 1 条件守护")
                    in_block = False
                elif dp_args_pat.match(line):
                    block_has_dp = True
                continue
            if dp_args_pat.match(line):
                problems.append(f"{f}: 第 {i + 1} 行裸传 --data-parallel-* 参数")
    if problems:
        return _fail(
            "; ".join(problems)
            + " —— vLLM 0.32.0 DP=1 传 --data-parallel-* 即触发 pydantic 崩溃 "
            "`data_parallel_external_lb can only be set when data_parallel_size > 1`"
            "(start_rank is not None 推断 hybrid LB → size_local=1 自动切 external LB → "
            "external LB 要求 dp>1)。修复: DP=1 不传五参数,DP>1 时移入 "
            "`if [ \"${DATA_PARALLEL_SIZE:-1}\" -gt 1 ]` 条件守护的 DP_ARGS 数组"
            "(官方指导: 单引擎独立实例不传任何 --data-parallel-* 参数)"
        )
    _pass("各 vllm 承载脚本无裸传 --data-parallel-* 参数(DP=1 防护,vLLM 0.32.0)")




def c31_chip_model_default_nonempty(ctx):
    """1.31 CHIP_MODEL 默认值非空且与 --chip-model 一致(硬性)。

    根因: 模板 generate_hixlep() 的 case 语句曾将空串 "" 归入 A5 分支
    (950DT|950PR|950|""),CHIP_MODEL 默认为空时 A2/A3 部署误入 A5 路径,
    尝试生成 hixlep 端点文件 → 报错 a5_hixlep/ 离线包缺失。
    修复后空串落入 *) 分支跳过 hixlep,但若产物脚本 CHIP_MODEL 默认仍为空,
    ModelArts 未注入 CHIP_MODEL env 时行为不确定,须强制非空且与确认值一致。

    检查逻辑: 若未提供 --chip-model 则 PASS(跳过);否则逐 vllm 承载脚本
    匹配 CHIP_MODEL="${CHIP_MODEL:-X}",X 为空 → FAIL,X 与 --chip-model
    不一致(a2/a3 须精确匹配;a5 须属于 950DT/950PR/950)→ FAIL。
    """
    chip = ctx.get("chip_model") or ""
    if not chip:
        _pass("未提供 --chip-model,H31 跳过")
        return
    a5_values = {"950dt", "950pr", "950"}
    for f in ctx["vllm_start_files"]:
        path = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(path):
            continue
        content = _read(path)
        m = re.search(r'CHIP_MODEL="\$\{CHIP_MODEL:-([^}]*)\}"', content)
        if not m:
            return _fail(f"{f} 未找到 CHIP_MODEL 变量定义")
        default_val = m.group(1)
        if not default_val:
            return _fail(
                f"{f} CHIP_MODEL 默认值为空——"
                "模板 case 语句空串曾归入 A5 分支导致 A2/A3 误触 hixlep 生成,"
                "须改为确认的芯片型号(如 a2/a3/310p/950DT)"
            )
        if chip == "a5":
            if default_val.lower() not in a5_values:
                return _fail(
                    f"{f} CHIP_MODEL 默认值='{default_val}' 与 --chip-model=a5 不一致,"
                    f"a5 须为 950DT/950PR/950 之一"
                )
        else:
            if default_val != chip:
                return _fail(
                    f"{f} CHIP_MODEL 默认值='{default_val}' != --chip-model={chip},"
                    "CHIP_MODEL 决定 hixlep/RoCE 通信路径选择,不一致会导致"
                    "A2/A3 误触 A5 hixlep 生成或反之"
                )
    _pass(f"各 vllm 承载脚本 CHIP_MODEL 默认值与 --chip-model={chip} 一致")

def _is_hybrid_mamba_model(ctx):
    """混合 Mamba+Attention 架构判定(Qwen3.5/3.6/3.8 系列,Qwen3_5ForConditionalGeneration)。

    信号: ① --doc-params.architectures 含 Qwen3_5ForConditionalGeneration;
    ② --model-doc-url 含 Qwen3.5/3.6/3.8(代理信号,保守判定)。
    """
    doc_params = ctx.get("doc_params") or {}
    model_doc_url = ctx.get("model_doc_url") or ""
    arch = doc_params.get("architectures") if isinstance(doc_params, dict) else None
    if isinstance(arch, str) and "Qwen3_5ForConditionalGeneration" in arch:
        return True
    return any(k in model_doc_url for k in ("Qwen3.5", "Qwen3.6", "Qwen3.8"))


# 混合 Mamba 模型 attention block_size 对齐值速查(经 vllm-ascend 版本派生,新版本实测后更新;
# 对齐与 prefix caching 开关无关,启动期 patch_mamba_config 强制执行)
MAMBA_BLOCK_SIZE_BY_VERSION = {"0.23": 1536, "0.30": 896}
# 未提供精确值时的保守下限(已知版本最大对齐值,低于此值在任一已知版本必崩)
KNOWN_MAX_MAMBA_BLOCK_SIZE = max(MAMBA_BLOCK_SIZE_BY_VERSION.values())


def c32_mamba_block_size_align(ctx):
    """1.32 混合 Mamba 模型 max-num-batched-tokens >= block_size(硬性,分级)。

    根因: 混合 Mamba+Attention 架构(如 Qwen3.8-27B 的 Qwen3_5ForConditionalGeneration)
    vLLM 启动期经 patch_mamba_config 把 attention block_size 对齐到固定值并硬断言
    block_size <= max_num_batched_tokens——**与 prefix caching 开关无关**。脚本
    --max-num-batched-tokens 小于该 block_size → 启动即崩(实测 Qwen3.8-27B decode
    设 512 < 1536 崩溃: AssertionError: In Mamba cache align mode, block_size (1536)
    must be <= max_num_batched_tokens (512))。

    检查逻辑(值版本相关,首次部署取值优先级见 SKILL.md 3.1,两级校验):
      传 --block-size: 逐 vllm 承载脚本精确比较,任一显式 --max-num-batched-tokens
        < block_size → FAIL(推荐 decode 调至 2×block_size-1);
      未传: 非混合模型 PASS 跳过;混合模型按已知版本最大对齐值(KNOWN_MAX,当前 1536)
        做保守下限校验,任一显式值 < KNOWN_MAX → FAIL(decode 512 即被此层拦截),
        通过时 WARN 提示按镜像版本/首启日志取得精确值后传 --block-size 精确校验。
    """
    block_size = ctx.get("block_size")
    values = []
    for f in ctx["vllm_start_files"]:
        path = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(path):
            continue
        for v in re.findall(r"--max-num-batched-tokens\s+(\d+)", _read(path)):
            values.append((f, int(v)))
    if not block_size:
        if not _is_hybrid_mamba_model(ctx):
            _pass("未提供 --block-size 且模型非混合 Mamba 架构,H32 跳过")
            return
        bad = [f"{f}={v}" for f, v in values if v < KNOWN_MAX_MAMBA_BLOCK_SIZE]
        if bad:
            return _fail(
                f"混合 Mamba 模型(Qwen3.5/3.6/3.8 系列)未提供 --block-size 且存在显式 "
                f"--max-num-batched-tokens 低于已知版本最大对齐值 {KNOWN_MAX_MAMBA_BLOCK_SIZE}: "
                f"{', '.join(bad)};vLLM 启动期 patch_mamba_config 强制对齐 attention "
                "block_size(与 prefix caching 开关无关,版本相关如 v0.23=1536/v0.30=896),"
                "低于实际对齐值启动即报 AssertionError: In Mamba cache align mode, "
                "block_size must be <= max_num_batched_tokens;取值优先级: ①镜像版本速查"
                f"({MAMBA_BLOCK_SIZE_BY_VERSION})②镜像内 vllm-ascend 源码/同版本 wheel "
                "③首启日志(二轮);未取得精确值时 decode 不得低于 "
                f"{KNOWN_MAX_MAMBA_BLOCK_SIZE}(推荐 2×1536-1=3071 或 4096)"
            )
        if values:
            _warn(
                f"混合 Mamba 模型未提供 --block-size,已按已知版本最大对齐值 "
                f"{KNOWN_MAX_MAMBA_BLOCK_SIZE} 保守校验通过;建议按镜像版本/首启日志取得精确 "
                "block_size 后传 --block-size 精确校验"
            )
        else:
            _pass("混合 Mamba 模型未显式设置 --max-num-batched-tokens(vLLM 默认值),H32 无校验对象(建议取得精确值传 --block-size)")
        return
    for f, v in values:
        if v < block_size:
            return _fail(
                f"{f} --max-num-batched-tokens {v} < block_size {block_size},"
                "混合 Mamba 模型启动触发 AssertionError: block_size must be <= "
                "max_num_batched_tokens,须调至 >= block_size(推荐 2×block_size-1)"
            )
    if values:
        _pass(f"各 vllm 承载脚本 --max-num-batched-tokens 均 >= block_size={block_size}")
    else:
        _pass("各 vllm 承载脚本未显式设置 --max-num-batched-tokens(vLLM 默认值),H32 无校验对象")


def c33_dense_pd_independent_engines(ctx):
    """1.33 稠密(非 MoE)模型 PD 独立引擎(硬性)。

    根因: vLLM 对非 MoE 模型的 DP rank 引擎强制独立(core.py: Non-MoE DP ranks
    are completely independent, so treat like DP=1, data_parallel_size 重写为 1),
    握手后 __post_init__ 重校验 kv_connector_extra_config dp_size 与引擎实际 dp:
    稠密模型误用单引擎跨实例 DP(PREFILL_DP_SIZE/DECODE_DP_SIZE>1)必报
    ValueError: KV transfer 'prefill' config has a conflicting data parallel size.
    Expected 1, but got N(实测 Qwen3.8-27B BF16 3P1D 单引擎 DP=3 崩溃)。
    稠密模型多 P/多 D 必须独立引擎(两值固定 1,多实例经单元 count 承载,routeserver
    路由全部实例);单引擎跨实例 DP 仅 MoE 模型可用(须提供 --moe-config 声明)。
    """
    if ctx["deploy_form"] != "pd":
        _pass("非 pd 形式,跳过稠密模型 PD 独立引擎校验")
        return
    if ctx.get("moe_config"):
        _pass("已提供 --moe-config(MoE 模型),允许单引擎跨实例 DP,跳过独立引擎校验")
        return
    problems = []
    for f in ("start_vllm_prefill.sh", "start_vllm_decode.sh"):
        path = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(path):
            problems.append(f"{f} 不存在")
            continue
        content = _read(path)
        for var in ("PREFILL_DP_SIZE", "DECODE_DP_SIZE"):
            m = re.search(rf'{var}="\$\{{{var}:-(\d+)}}"', content)
            if m and int(m.group(1)) > 1:
                problems.append(
                    f"{f} {var} 默认值={m.group(1)} >1: 未提供 --moe-config(稠密模型)不支持"
                    "单引擎跨实例 DP——vLLM 非 MoE DP 引擎被强制独立(data_parallel_size=1),"
                    "握手后 kv 配置 dp_size 校验冲突报 ValueError: KV transfer 'prefill' "
                    "config has a conflicting data parallel size. Expected 1, but got N;"
                    "稠密模型多 P/多 D 须独立引擎(该值固定 1,多实例经单元 count 承载,"
                    "routeserver 路由全部实例);MoE 单引擎 DP 须提供 --moe-config 声明"
                )
    if problems:
        return _fail("; ".join(problems))
    _pass("pd 形式未声明 MoE(--moe-config 缺省): prefill/decode 独立引擎(PREFILL_DP_SIZE/DECODE_DP_SIZE=1)")


def c34_api_node_omit_dp_start_rank(ctx):
    """1.34 API 节点省略 --data-parallel-start-rank(硬性)。

    根因: vLLM ≥0.30.0 EngineArgs 按 `start_rank is not None and not headless`
    推断 hybrid LB,data_parallel_size_local=1 时自动切 external LB(启动日志先报
    data_parallel_hybrid_lb is not eligible ... autoswitch to data_parallel_external_lb),
    远端 --headless 引擎注册被拒,master 侧 wait_for_engine_startup 抛
    RuntimeError: Remote engine N must not use --headless in external or hybrid
    dp lb mode 后 ERR99999 退出。官方多节点 DP 通用规则: API 节点(rank 0,
    非 headless)省略 --data-parallel-start-rank,由 vLLM 自动推断 rank 0 并保留
    内部 DP LB;仅 rank>0 的 headless 节点显式设置。

    校验逻辑: multi_node 校验 start_vllm_master.sh,pd 校验 start_vllm_prefill.sh/
    start_vllm_decode.sh(组内 rank 0 头实例即 API 节点);worker 脚本豁免(headless
    节点必须显式设置 start-rank)。传 start-rank 时必须由 DP_START_RANK>0 条件包裹
    经 DP_ARGS+=(...) 追加,禁止在 DP_ARGS=(...) 数组字面量内无条件传入。
    """
    deploy_form = ctx["deploy_form"]
    targets = {
        "multi_node": ["start_vllm_master.sh"],
        "pd": ["start_vllm_prefill.sh", "start_vllm_decode.sh"],
    }.get(deploy_form)
    if not targets:
        _pass(f"非 multi_node/pd 形式({deploy_form}),跳过 API 节点 start-rank 省略校验")
        return
    if ctx.get("is_unified"):
        _pass("定制统一脚本布局(start_vllm.sh 角色分支混合),H34 跳过自动校验(生成时按 rank>0 条件包裹 start-rank)")
        return
    problems = []
    for f in targets:
        path = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(path):
            continue
        content = _read(path)
        if "--data-parallel-start-rank" not in content:
            continue
        in_array_literal = bool(re.search(r"DP_ARGS=\([^)]*--data-parallel-start-rank", content))
        has_guarded_append = bool(re.search(r"DP_ARGS\+=\(\s*--data-parallel-start-rank", content))
        has_rank_guard = bool(re.search(r'if \[ "\$\{DP_START_RANK[^\n]*-g[te] 0', content))
        if in_array_literal or not has_guarded_append or not has_rank_guard:
            problems.append(
                f"{f}: --data-parallel-start-rank 须由 DP_START_RANK>0 条件包裹经 DP_ARGS+=(...) "
                f"追加,不得在 DP_ARGS=(...) 数组字面量内无条件传入"
            )
    if problems:
        return _fail(
            "; ".join(problems)
            + " —— vLLM ≥0.30.0 对'start_rank 已设且非 headless'的节点(API 节点)推断 "
            "external/hybrid LB,dp_local=1 时自动切 external LB,远端 --headless 引擎被拒"
            "(RuntimeError: Remote engine N must not use --headless in external or hybrid "
            "dp lb mode)。修复: API 节点(rank 0)省略 --data-parallel-start-rank(自动推断 0 "
            "并保留内部 DP LB),仅 rank>0 的 headless 节点显式设置(官方多节点 DP 通用规则)"
        )
    _pass("API 节点承载脚本(multi_node master/pd prefill+decode)省略 rank 0 的 "
          "--data-parallel-start-rank(rank>0 条件包裹经 DP_ARGS+= 追加)")


def c35_max_model_len_measured_cap(ctx):
    """1.35 max_model_len 实测上限对照(硬性,违反=启动即崩 "To serve at least one request ...")。

    根因(GLM-5.2-w8a8c8 A3 TP16 1P1D 实测复盘,两次复现): vLLM 启动硬校验要求 KV cache
    至少装下 1 条 max_model_len 请求,单卡剩余 KV ≥ 单 token KV/卡 × max_model_len 时才放行;
    1.1 显存公式判据"剩余 KV ≥ 1GB"与 max_model_len 无关(实测剩余 KV 1.56GiB ≥ 1GB 过
    公式,但 32768 单请求需 1.69GiB(≈53.4KB/token/卡),差 0.13GiB 启动即崩);且 EP16 的
    HCCL_BUFFSIZE×通信域、MooncakeConnectorV2 传输缓冲、MegaMoe sym buffer、MTP draft
    等 PD/MoE/Mooncake 未计开销 ~3.1GB/卡致公式高估剩余 KV(预估 4.66GB vs 实测 1.56GB)。
    故同模型同拓扑已实测出的上限(引擎报错 "estimated maximum model length is Z" 反推,
    实测 GLM-5.2-w8a8c8 TP16 = 30080)必须优先于文档示例值,取 min(文档示例值, 上限−余量)。

    校验逻辑: --max-model-len-cap 传入实测上限时,逐 vllm 承载脚本校验 MAX_MODEL_LEN
    默认值 ≤ 上限(超出 FAIL);未提供时 PASS 并提示已有实测上限时建议提供。
    """
    cap = ctx.get("max_model_len_cap")
    if not cap:
        _pass("未提供 --max-model-len-cap,H35 跳过(同模型同拓扑已有实测上限时建议提供: "
              "引擎报错 'estimated maximum model length is Z' 反推,如 GLM-5.2-w8a8c8 TP16=30080)")
        return
    problems = []
    for f in ctx["vllm_start_files"]:
        path = os.path.join(ctx["artifact_dir"], f)
        if not os.path.isfile(path):
            continue
        content = _read(path)
        m = re.search(r'MAX_MODEL_LEN="\$\{MAX_MODEL_LEN:-(\d+)\}"', content)
        if not m:
            problems.append(f"{f} 未找到 MAX_MODEL_LEN 变量定义")
            continue
        cur = int(m.group(1))
        if cur > cap:
            problems.append(
                f"{f} MAX_MODEL_LEN={cur} > 实测上限 {cap}——vLLM 启动硬校验要求单卡 KV cache "
                f"装下至少 1 条 max_model_len 请求,超出即崩 'To serve at least one request "
                f"with the model's max seq len ({cur}), X GiB is needed, larger than the "
                f"available KV cache memory'(实测 GLM-5.2-w8a8c8 TP16: 剩余 KV 1.56GiB ≥ 1GB "
                f"过 1.1 公式,但 32768 单请求需 1.69GiB,差 0.13GiB 即崩)。"
                f"修复: MAX_MODEL_LEN ≤ {cap}(建议留余量,如 cap-1024 档)"
            )
    if problems:
        return _fail("; ".join(problems))
    _pass(f"各 vllm 承载脚本 MAX_MODEL_LEN ≤ 实测上限 {cap}")


# ---------- 注册检查项 ----------

def register():
    global HARD_CHECKS, SOFT_CHECKS
    HARD_CHECKS = [
        ("H01", "1.1 产物文件齐全", c01_file_completeness),
        ("H02", "1.2 LF 行尾", c02_lf_line_ending),
        ("H03", "1.3 bash 语法", c03_bash_syntax),
        ("H04", "1.4 bash 数组(禁 sh)", c04_bash_array_not_sh),
        ("H05", "1.5 权重挂载自检", c05_model_weight_check),
        ("H06", "1.6 端口一致性", c06_port_consistency),
        ("H07", "1.7 探针命令", c07_probe_cmd),
        ("H08", "1.8 多实例/PD分离适配", c08_multi_node_adaptation),
        ("H09", "1.9 PD 分离适配", c09_pd_role_adaptation),
        ("H10", "1.10 相对路径定位", c10_relative_path),
        ("H11", "1.11 模型文档必备参数", c11_doc_params_hard),
        ("H12", "1.12 TP_SIZE 固定值与文档一致", c12_tp_size_match),
        ("H13", "1.13 角色专属参数归属校验", c13_role_specific_args),
        ("H14", "1.14 --headless 与 DP LB 模式匹配", c14_headless_dp_lb_match),
        ("H15", "1.15 量化参数 × 权重文件交叉校验", c15_quant_weight_match),
        ("H16", "1.16 PD 模板 kv-transfer-config 变量化", c16_kv_transfer_tp_dp_var),
        ("H17", "1.17 enable_flashcomm1 × TP_SIZE 通用交叉校验", c17_flashcomm1_tp_match),
        ("H18", "1.18 第一推理单元不能是 worker/decode", c18_first_unit_not_worker_decode),
        ("H19", "1.19 PD 分离 kv_port 范围校验", c19_pd_kv_port_range),
        ("H20", "1.20 health_check.sh decode 探本地 /health", c20_health_check_decode_probe_local),
        ("H21", "1.21 health_check.sh PP/DP worker 进程匹配", c21_health_check_worker_process_match),
        ("H22", "1.22 health_check.sh decode PORT 按 DP rank 推导", c22_health_check_decode_port_dp_rank),
        ("H23", "1.23 PP master_port 独立于 API port", c23_pp_master_port_independent),
        ("H24", "1.24 health_check.sh multi_node worker 探针探 master", c24_health_check_multi_node_worker_probe_master),
        ("H25", "1.25 multi_node DP_START_RANK/DP_SIZE 动态推导", c25_multi_node_dp_start_rank_dynamic),
        ("H26", "1.26 PD 分离 MODEL_ARGS 填充约束", c26_pd_model_args_constraints),
        ("H27", "1.27 TP≥8 + 混合注意力架构 enforce-eager", c27_tp8_hybrid_attn_enforce_eager),
        ("H28", "1.28 MoE 模型 HCCL_BUFFSIZE 通信窗口预算", c28_moe_hccl_buffsize_budget),
        ("H29", "1.29 PD RouteServer 配置生成正确性", c29_routeserver_config_generation),
        ("H30", "1.30 DP 五参数条件包裹(vLLM 0.32.0 DP=1 崩溃防护)", c30_dp_args_conditional_wrap),
        ("H31", "1.31 CHIP_MODEL 默认值非空且与 --chip-model 一致", c31_chip_model_default_nonempty),
        ("H32", "1.32 混合 Mamba 模型 max-num-batched-tokens>=block_size", c32_mamba_block_size_align),
        ("H33", "1.33 稠密(非 MoE)模型 PD 独立引擎", c33_dense_pd_independent_engines),
        ("H34", "1.34 API 节点省略 --data-parallel-start-rank(rank>0 条件包裹)", c34_api_node_omit_dp_start_rank),
        ("H35", "1.35 max_model_len 实测上限对照(单请求 KV 装不下拦截)", c35_max_model_len_measured_cap),
    ]
    SOFT_CHECKS = [
        ("S01", "2.1 模型文档性能参数齐全度", s01_doc_params_soft),
        ("S02", "2.2 昇腾环境变量", s02_ascend_env),
        ("S03", "2.3 TP/DP 匹配", s03_tp_dp_match),
        ("S04", "2.4 部署配置建议", s04_deploy_config_advice),
    ]


def parse_args():
    p = argparse.ArgumentParser(description="校验 ModelArts 部署产物可用性与性能最优性")
    p.add_argument("--artifact-dir", required=True, help="本地产物目录(如 ./Qwen3-8B-pd)")
    p.add_argument("--deploy-form", required=True,
                   choices=["single", "multi_node", "pd"],
                   help="部署形式: single(单机部署)/multi_node(多机部署)/pd(PD 分离部署)")
    p.add_argument("--doc-params", default="",
                   help="模型文档推荐启动参数 JSON(性能检查对照),如 "
                        '{"max-model-len":"131072","quantization":"ascend"};'
                        '下划线开头键为元字段不参与内容比对: _topology 标注参数来源拓扑(如 '
                        '"_topology":"TP16/DP1",与 --tp-size 不一致时 WARN 提示跨拓扑移植须重新推导);'
                        '含 --speculative-config/--additional-config 键即声明目标模型文档 PD 示例携带该参数'
                        '(H26 文档背书,PD MODEL_ARGS 约束降级 WARN 由用户裁决)')
    p.add_argument("--model-doc-url", default="", help="vllm-ascend 模型文档 URL(仅记录核对来源)")
    p.add_argument("--expect-port", type=int, default=8080, help="期望监听端口(默认 8080)")
    p.add_argument("--tp-size", type=int, default=None, help="期望 TP(卡数)")
    p.add_argument("--dp-size", type=int, default=None, help="期望 DP(组内 DP 总秩数=data-parallel-size)")
    p.add_argument("--chip-model", default="", choices=["", "a2", "a3", "a5"],
                   help="目标芯片型号(H31 CHIP_MODEL 默认值一致性校验;A5 部署必传)")
    p.add_argument("--num-attention-heads", type=int, default=None,
                   help="模型注意力头数(从模型 config.json 的 num_attention_heads 获取)。"
                        "提供后 H12 硬性校验 TP 必须能被头数整除(头数 24 + TP=16 → "
                        "vLLM 启动硬校验崩溃 ValueError: attention heads must be "
                        "divisible by tensor parallel size)")
    p.add_argument("--moe-config", default="",
                   help="模型 config.json 的 MoE 参数 JSON"
                        "(hidden_size/n_routed_experts/num_experts_per_tok/n_shared_experts),"
                        "MoE 模型建议提供。提供后 H28 硬性按 plog NEEDED_HCCL_BUFFSIZE 公式"
                        "保守估算 HCCL_BUFFSIZE 需求(实测 GLM-5.3 TP8/PP2/EP8 需 2415MB,"
                        "actual=2×HCCL_BUFFSIZE,不足报 errno 561002 tiling 失败即 FAIL;"
                        'plog 实测调优值传 {"plog_verified": true} 跳过)')
    p.add_argument("--block-size", type=int, default=None,
                   help="模型混合 Mamba 注意力 block_size(vLLM 启动期 patch_mamba_config "
                        "强制对齐值,与 prefix caching 开关无关,按 vllm-ascend 版本派生: "
                        "v0.23=1536/v0.30=896)。H32 分级校验: 提供后逐 vllm 承载脚本精确比较 "
                        "--max-num-batched-tokens >= block_size(否则启动 AssertionError: "
                        "In Mamba cache align mode, block_size must be <= max_num_batched_tokens);"
                        "未提供时混合 Mamba 模型按已知版本最大对齐值做保守下限校验(低于即 FAIL)并 WARN "
                        "提示取得精确值(取值优先级: 镜像版本速查/镜像内 vllm-ascend 源码/首启日志)")
    p.add_argument("--max-model-len-cap", type=int, default=None,
                   help="max_model_len 实测上限(同模型同拓扑引擎报错 'estimated maximum "
                        "model length is Z' 反推,如 GLM-5.2-w8a8c8 TP16=30080)。"
                        "提供后 H35 硬性校验各 vllm 承载脚本 MAX_MODEL_LEN 默认值 ≤ 上限——"
                        "vLLM 启动硬校验要求单卡 KV cache 装下至少 1 条 max_model_len 请求,"
                        "超出即崩 'To serve at least one request with the model's max seq "
                        "len (N), X GiB is needed, larger than the available KV cache memory';"
                        "实测上限优先于文档示例值(文档示例值本身可能超上限)")
    if len(sys.argv) == 1:
        p.print_help()
        sys.exit(0)
    return p.parse_args()


def main():
    args = parse_args()
    if not os.path.isdir(args.artifact_dir):
        print(f"[错误] 产物目录不存在: {args.artifact_dir}")
        return 2
    try:
        doc_params = json.loads(args.doc_params) if args.doc_params else {}
    except json.JSONDecodeError as e:
        print(f"[错误] --doc-params 不是合法 JSON: {e}")
        return 2
    try:
        moe_config = json.loads(args.moe_config) if args.moe_config else {}
    except json.JSONDecodeError as e:
        print(f"[错误] --moe-config 不是合法 JSON: {e}")
        return 2

    # ---------- 上下文布局推导(各检查项共用) ----------
    # 标准角色布局: single=统一脚本;multi_node=master/worker 专用脚本;pd=routeserver/prefill/decode 专用脚本;
    # 定制 PD 统一脚本布局(pd 且存在 start_vllm.sh 且不存在三角色脚本)走 legacy 分支
    if args.deploy_form == "multi_node":
        start_files = ["start_vllm_master.sh", "start_vllm_worker.sh"]
        health_files = ["health_check_master.sh", "health_check_worker.sh"]
    elif args.deploy_form == "pd":
        start_files = ["start_vllm_routeserver.sh", "start_vllm_prefill.sh", "start_vllm_decode.sh"]
        health_files = ["health_check_routeserver.sh", "health_check_prefill.sh", "health_check_decode.sh"]
    else:
        start_files = ["start_vllm.sh"]
        health_files = ["health_check.sh"]
    is_unified = False
    if args.deploy_form == "pd":
        is_unified = (os.path.isfile(os.path.join(args.artifact_dir, "start_vllm.sh"))
                      and not any(os.path.isfile(os.path.join(args.artifact_dir, f)) for f in start_files))
    if is_unified:
        start_files = ["start_vllm.sh"]
        health_files = ["health_check.sh"]
    # vllm 承载脚本(承载 vllm serve 的启动脚本,routeserver.sh 运行 RouteServer 豁免)
    vllm_start_files = [f for f in start_files if f != "start_vllm_routeserver.sh"]

    ctx = {
        "artifact_dir": args.artifact_dir,
        "deploy_form": args.deploy_form,
        "doc_params": doc_params,
        "model_doc_url": args.model_doc_url,
        "expect_port": args.expect_port,
        "tp_size": args.tp_size,
        "dp_size": args.dp_size,
        "chip_model": args.chip_model,
        "attention_heads": args.num_attention_heads,
        "moe_config": moe_config,
        "block_size": args.block_size,
        "max_model_len_cap": args.max_model_len_cap,
        "start_files": start_files,
        "vllm_start_files": vllm_start_files,
        "health_files": health_files,
        "is_unified": is_unified,
    }

    register()
    global FAIL_COUNT, WARN_COUNT
    FAIL_COUNT = 0
    WARN_COUNT = 0
    print(f"=== 部署产物自检: {args.artifact_dir} (部署形式: {args.deploy_form}) ===")
    print(f"--- 可用性检查(硬性,FAIL 不得上传) ---")
    for code, title, fn in HARD_CHECKS:
        print(f"{code} {title}")
        try:
            fn(ctx)
        except Exception as e:
            _fail(f"检查异常: {e}")
    print(f"--- 性能最优检查(软性,WARN 提示不阻断) ---")
    for code, title, fn in SOFT_CHECKS:
        print(f"{code} {title}")
        try:
            fn(ctx)
        except Exception as e:
            _warn(f"检查异常: {e}")

    print("=== 自检结果 ===")
    if FAIL_COUNT:
        print(f"FAIL: {FAIL_COUNT} 项硬性检查未通过,禁止上传 OBS(按 references/artifact-check.md 修复后重跑)")
        return 1
    if WARN_COUNT:
        print(f"WARN: {WARN_COUNT} 项软性检查提示(不阻断上传,按需优化)")
    print("PASS: 全部硬性检查通过,可上传 OBS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
