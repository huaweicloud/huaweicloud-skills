#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型预热模式下的推理规格(custom_spec)计算与校验。

依据 references/model-image-warmup-guide.md §6:
  - CPU/内存按节点**总量**(status.resources)分摊,预留 25 核 / 150 GiB 给系统与进程开销;
  - 内存还需扣除**预热任务已占用内存**(ListWorkloads 中 warmUpTask 的 resourceRequirement.memory);
  - 卡余量(status.availableResources)仅用于排队判定,不参与 CPU/内存分摊;
  - A3(910C) ascend = card × 2,非 A3(A2/910B、A5/950、310P) ascend = card;
  - routeserver 固定 card=0 / cpu=8 / memory=32768Mi,不参与公式。

退出码: 0 = 可下发(含"卡余量不足→排队"),1 = 校验失败禁止下发,2 = 参数/解析错误。
"""
import argparse
import json
import math
import sys

RESERVE_CPU = 25          # 核
RESERVE_MEM_GB = 150      # GiB
ROUTESERVER_CPU = 8
ROUTESERVER_MEM_MI = 32768
A3_CHIPS = {"a3", "910c"}


def parse_cpu_cores(value):
    """'191450m' -> 191.45 ; '191.45' -> 191.45 ; 191 -> 191.0"""
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if s.endswith("m"):
        return float(s[:-1]) / 1000.0
    return float(s)


def parse_memory_mi(value):
    """'1506275Mi' -> 1506275 ; '1470.97Gi' -> Mi ; 纯数字按 Mi。"""
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    units = (("Ki", 1.0 / 1024), ("Mi", 1.0), ("Gi", 1024.0), ("Ti", 1024.0 * 1024),
             ("K", 1.0 / 1024), ("M", 1.0), ("G", 1024.0), ("T", 1024.0 * 1024))
    for suffix, factor in units:
        if s.endswith(suffix):
            return float(s[: -len(suffix)]) * factor
    return float(s)


def load_node(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    # 兼容: 直接传 ShowPoolNode 响应 / 传 {resources, availableResources} / 传 {status:{...}}
    status = data.get("status") if isinstance(data.get("status"), dict) else data
    resources = status.get("resources") or {}
    avail = status.get("availableResources") or status.get("remainingResources") or {}
    if not resources:
        sys.exit("[错误] 节点 JSON 缺少 status.resources(需 ShowPoolNode 原始响应)")
    return status, resources, avail


def main():
    p = argparse.ArgumentParser(description="计算模型预热模式下的 custom_spec 并校验")
    p.add_argument("--node-json", required=True, help="ShowPoolNode 响应 JSON 文件")
    p.add_argument("--tp", type=int, required=True, help="单元卡数 UNIT_CARDS(=TP_SIZE)")
    p.add_argument("--chip-model", required=True, choices=["a2", "a3", "a5", "310p"],
                   help="目标芯片型号(决定 ascend 与 card 的关系)")
    p.add_argument("--deploy-form", default="pd", choices=["single", "multi_node", "pd"],
                   help="部署形式;仅 pd 才把 routeserver 计入聚合(默认 pd)")
    p.add_argument("--roles", default="prefill,decode",
                   help="需要 custom_spec 的推理单元,逗号分隔(默认 prefill,decode)")
    p.add_argument("--warmup-memory-gib", type=float, default=0.0,
                   help="预热任务已占用内存(GiB),取 ListWorkloads 中 warmUpTask 的 resourceRequirement.memory")
    p.add_argument("--routeserver-cpu", type=int, default=ROUTESERVER_CPU)
    p.add_argument("--routeserver-memory", type=int, default=ROUTESERVER_MEM_MI)
    p.add_argument("--json-out", help="把结果写入该 JSON 文件")
    args = p.parse_args()

    if args.tp <= 0:
        sys.exit("[错误] --tp 必须为正整数")

    status, resources, avail = load_node(args.node_json)
    try:
        total_cards = int(float(resources["card"]))
        cpu_total = parse_cpu_cores(resources["cpu"])
        mem_total = parse_memory_mi(resources["memory"])
    except (KeyError, ValueError) as e:
        sys.exit(f"[错误] 解析节点 resources 失败: {e}")

    mem_headroom = mem_total / 1024.0 - RESERVE_MEM_GB - args.warmup_memory_gib
    if cpu_total <= RESERVE_CPU or mem_headroom <= 0:
        sys.exit(
            f"[错误] 节点总量不足以按公式切分: cpu_total={cpu_total:.2f}核(需 >{RESERVE_CPU})、"
            f"memory_total={mem_total / 1024.0:.2f}GiB − 预留 {RESERVE_MEM_GB}GiB − "
            f"预热占用 {args.warmup_memory_gib:.2f}GiB = {mem_headroom:.2f}GiB(需 >0),"
            "禁止下发负数/零值 custom_spec"
        )

    roles = [r.strip() for r in args.roles.split(",") if r.strip()]
    specs = {}
    for role in roles:
        cpu = int(math.floor((cpu_total - RESERVE_CPU) / total_cards * args.tp))
        mem_g = mem_headroom / total_cards * args.tp
        mem_mi = int(math.floor(mem_g * 1024))
        ascend = args.tp * 2 if args.chip_model in A3_CHIPS else args.tp
        if cpu <= 0 or mem_mi <= 0:
            sys.exit(f"[错误] {role} 计算结果非正(cpu={cpu}, memory={mem_mi}Mi),节点余量不足")
        specs[role] = {"arch": "arm64", "ascend": ascend, "card": float(args.tp),
                       "cpu": cpu, "memory": float(mem_mi)}

    if args.deploy_form == "pd":
        specs["routeserver"] = {"arch": "arm64", "card": 0.0,
                                "cpu": args.routeserver_cpu,
                                "memory": float(args.routeserver_memory)}

    sum_cpu = sum(s["cpu"] for s in specs.values())
    sum_mem = sum(s["memory"] for s in specs.values())
    need_cards = args.tp * len(roles)
    cards_free = int(float(avail.get("card", 0))) if avail else 0

    errors = []
    if sum_cpu > cpu_total:
        errors.append(f"聚合 CPU {sum_cpu} > 节点总量 {cpu_total:.2f}")
    if sum_mem > mem_total:
        errors.append(f"聚合内存 {sum_mem:.0f}Mi > 节点总量 {mem_total:.0f}Mi")
    for role, s in specs.items():
        if role == "routeserver":
            continue
        expect = s["card"] * 2 if args.chip_model in A3_CHIPS else s["card"]
        if s["ascend"] != expect:
            errors.append(f"{role} ascend={s['ascend']} 与 chip-model={args.chip_model} 规则不符")

    result = {
        "chip_model": args.chip_model,
        "deploy_form": args.deploy_form,
        "tp": args.tp,
        "node": {
            "total_cards": total_cards,
            "cpu_total_cores": round(cpu_total, 2),
            "memory_total_mi": round(mem_total, 1),
            "available_cards": cards_free,
        },
        "reserve": {"cpu_cores": RESERVE_CPU, "memory_gib": RESERVE_MEM_GB,
                    "warmup_memory_gib": args.warmup_memory_gib},
        "custom_specs": specs,
        "aggregate": {"cpu": sum_cpu, "memory_mi": int(sum_mem), "cards": need_cards},
        "schedule": "ok" if cards_free >= need_cards else "pending_queue",
        "errors": errors,
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

    if errors:
        print("[FAIL] " + "; ".join(errors), file=sys.stderr)
        return 1
    if cards_free < need_cards:
        print(f"[WARN] 节点仅剩 {cards_free} 卡,需 {need_cards} 卡: 服务将进入排队(Pending),"
              "资源释放后自动调度(不阻断创建,不改小 custom_spec)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
