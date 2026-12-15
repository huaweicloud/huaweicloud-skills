#!/usr/bin/env python3
"""修正 hixlep 目录下的 ub_endpoint_npu_*.json 文件名，使其与 vLLM 实际使用的
visible_device_index 对齐。

背景（A5 / 950DT PD 分离）：
- generate_ep.py 按 hccl_rootinfo.json 的 device_id（通常是 Chip Phy-ID，如 2/3/...）命名
  ub_endpoint_npu_<device_id>.json；
- vLLM 的 setup_ascend_local_comm_res(visible_device_index, ...) 按
  ASCEND_RT_VISIBLE_DEVICES 中的设备编号读取 ub_endpoint_npu_<visible_device_index>.json；
- 当 Pod 只分配部分 NPU 且物理编号非 0 起始时（例如 Pod 分到物理 NPU 2/3，而
  npu-smi 的 NPU ID 是 0/1），两者会不一致：旧逻辑无条件按 NPU ID 重命名会把
  vLLM 需要的 npu_2/npu_3 删掉，导致 FileNotFoundError。

修复策略（按优先级，任何一步无法确定都保留全部文件，避免误删）：
1. 先判断 ASCEND_RT_VISIBLE_DEVICES 的编号域：
   - 是 Chip Phy-ID（如 Pod 分到物理 NPU 2/3，env=2,3）→ 保留同名文件，删除其余；
   - 是 npu-smi 的 NPU ID（如 env=0,1，物理 Chip Phy-ID 为 2/3）→ 把对应
     Chip Phy-ID 文件重命名为 NPU ID 文件名，删除其余；
   - 两者都匹配（编号恰好重合）→ 优先保留同名文件；
2. 未设置/无法解析 ASCEND_RT_VISIBLE_DEVICES → 保留 generate_ep.py 生成的全部文件；
3. 可见设备中有编号找不到 endpoint 文件且无法映射 → 放弃本次变更并告警，保留全部文件；
4. 无法解析 npu-smi 映射 → 保留全部文件（不做删除/重命名）。

用法（目标机器，需 root）：
    sudo python3 fix_ub_endpoint.py        # 先预览计划
    sudo python3 fix_ub_endpoint.py -y     # 确认执行
"""
import os
import re
import subprocess
import sys

HIXLEP_DIR = os.environ.get("HIXLEP_DIR", "/etc/hixlep")
PATTERN = re.compile(r"^ub_endpoint_npu_(\d+)\.json$")


def parse_visible_devices(raw):
    """解析 ASCEND_RT_VISIBLE_DEVICES。

    支持逗号分隔、区间（如 0,2-4）、all/none。返回排序去重后的整数列表；
    未设置或无法解析时返回 []（表示不做可见设备过滤，保留全部文件）。
    """
    raw = (raw or "").strip()
    if not raw or raw.lower() in ("all", "none", "-1"):
        return []
    out = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a, b = a.strip(), b.strip()
            if not (a.isdigit() and b.isdigit()):
                return []
            lo, hi = int(a), int(b)
            if lo > hi:
                return []
            out.extend(range(lo, hi + 1))
            continue
        if not part.isdigit():
            return []
        out.append(int(part))
    return sorted(set(out))


def get_phy_to_npu_map():
    """解析 npu-smi info -m，返回 {Chip Phy-ID: NPU ID}；失败返回 {}。"""
    try:
        out = subprocess.run(
            ["npu-smi", "info", "-m"], capture_output=True, text=True, timeout=30
        ).stdout
    except Exception:
        return {}
    mapping = {}
    header = False
    for line in out.splitlines():
        cols = line.split()
        if cols[:2] == ["NPU", "ID"]:
            header = True
            continue
        if header and len(cols) >= 4 and cols[0].isdigit() and cols[3].isdigit():
            mapping[int(cols[3])] = int(cols[0])
    return mapping


def list_endpoint_files(dirpath):
    files = {}
    for name in os.listdir(dirpath):
        m = PATTERN.match(name)
        if m:
            files[int(m.group(1))] = name
    return files


def plan_changes(visible, phy_to_npu, dirpath):
    """计算删除/重命名计划。

    返回 (to_delete, to_rename, note)：
      to_delete: 文件名列表
      to_rename: [(旧文件名, 新文件名)]
      note: 说明/告警（空字符串表示正常）

    关键：visible 的编号域必须判定为 Chip Phy-ID 还是 NPU ID，不能只看
    “同名文件是否存在”。例如 visible=0,1、物理 Chip Phy-ID=2,3 时，npu_0/npu_1
    虽然存在，但内容是物理设备 0/1 的，必须用 npu_2/npu_3 重命名覆盖。
    """
    files = list_endpoint_files(dirpath)
    if not files:
        return [], [], "未找到 ub_endpoint_npu_*.json 文件"

    if not visible:
        return [], [], (
            "ASCEND_RT_VISIBLE_DEVICES 未设置或无法解析，保留全部 "
            f"{len(files)} 个文件"
        )
    if not phy_to_npu:
        return [], [], (
            "无法解析 npu-smi 的 Chip Phy-ID<->NPU ID 映射，"
            f"保留全部 {len(files)} 个文件不做变更"
        )

    visible_set = set(visible)
    phy_set = set(phy_to_npu.keys())
    npu_set = set(phy_to_npu.values())

    if visible_set <= phy_set and visible_set <= npu_set:
        # 编号域重合：优先按 Chip Phy-ID（同名文件）处理
        domain = "phy" if all(t in files for t in visible_set) else "npu"
    elif visible_set <= phy_set:
        domain = "phy"
    elif visible_set <= npu_set:
        domain = "npu"
    else:
        return [], [], (
            f"可见设备 {sorted(visible_set)} 既不属于 Chip Phy-ID 集合 "
            f"{sorted(phy_set)}，也不属于 NPU ID 集合 {sorted(npu_set)}，"
            "保留全部文件不做变更"
        )

    if domain == "phy":
        missing = sorted(t for t in visible_set if t not in files)
        if missing:
            return [], [], (
                f"可见设备 {missing} 缺少 endpoint 文件，保留全部文件不做变更"
            )
        to_delete = [name for idx, name in files.items() if idx not in visible_set]
        return to_delete, [], ""

    # domain == "npu"：把 Chip Phy-ID 文件重命名为可见的 NPU ID 文件名
    npu_to_phy = {npu: phy for phy, npu in phy_to_npu.items()}
    keep_sources = set()
    to_rename = []
    missing = []
    for target in sorted(visible_set):
        src = npu_to_phy.get(target)
        if src is None or src not in files:
            missing.append(target)
            continue
        keep_sources.add(src)
        to_rename.append((files[src], f"ub_endpoint_npu_{target}.json"))

    if missing:
        return [], [], (
            f"NPU ID {missing} 找不到对应 Chip Phy-ID 的 endpoint 文件"
            f"（映射={phy_to_npu}），保留全部文件不做变更"
        )
    if len(keep_sources) != len(to_rename):
        return [], [], "多个可见设备映射到同一个 Chip Phy-ID 文件，保留全部文件不做变更"
    target_indices = {int(PATTERN.match(new).group(1)) for _, new in to_rename}
    if target_indices & keep_sources:
        return [], [], "重命名目标与其它可见设备的源文件冲突，保留全部文件不做变更"

    # 先删除非源文件（含可能存在的旧目标文件），再执行重命名
    to_delete = [name for idx, name in files.items() if idx not in keep_sources]
    return to_delete, to_rename, ""


def main():
    visible = parse_visible_devices(os.environ.get("ASCEND_RT_VISIBLE_DEVICES"))
    phy_to_npu = get_phy_to_npu_map()
    if not phy_to_npu:
        print("警告：未解析到 NPU ID / Chip Phy-ID 映射（npu-smi info -m 无输出或不可用）",
              file=sys.stderr)

    print(f"ASCEND_RT_VISIBLE_DEVICES={visible if visible else '(未设置/不可解析)'}")
    print(f"Chip Phy-ID <-> NPU ID 映射: {phy_to_npu}")

    to_delete, to_rename, note = plan_changes(visible, phy_to_npu, HIXLEP_DIR)
    if note:
        print(note)
    print("计划删除:")
    for n in to_delete:
        print(f"  rm {os.path.join(HIXLEP_DIR, n)}")
    print("计划重命名:")
    for old, new in to_rename:
        print(f"  {os.path.join(HIXLEP_DIR, old)} -> {os.path.join(HIXLEP_DIR, new)}")

    if not to_delete and not to_rename:
        print("无变更")
        return
    if "-y" not in sys.argv and "--yes" not in sys.argv:
        print("以上为预览。确认执行请加 -y/--yes")
        return

    for n in to_delete:
        os.remove(os.path.join(HIXLEP_DIR, n))
        print(f"已删除 {n}")
    for old, new in to_rename:
        src, dst = os.path.join(HIXLEP_DIR, old), os.path.join(HIXLEP_DIR, new)
        if os.path.exists(dst):
            print(f"警告: 目标 {new} 已存在，跳过 {old}")
            continue
        os.rename(src, dst)
        print(f"已重命名 {old} -> {new}")


if __name__ == "__main__":
    main()
