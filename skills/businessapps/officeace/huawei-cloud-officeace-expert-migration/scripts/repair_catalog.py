#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catalog.json 结构体检与修复（默认只读，--fix 才写盘）。

用途：体检并修复 catalog.json 结构。参数：--home/--app-root/--fix。返回值：退出码 0=无问题或已修复，1=有问题未修。

背景（2026-12-08 实测事故）：迁移只 upsert experts，文件若原本没有 breeds 键，
写出来就是「只有 experts」格式；应用启动主流程执行 `for (let l of g.breeds)`，
undefined 不可迭代 → TypeError: g.breeds is not iterable → api 进程 exit 1，
表现为「迁移报成功、重启起不来」。空数组可迭代，键必须在。

用法：
  python repair_catalog.py                       # 只体检
  python repair_catalog.py --fix                 # 补齐四键（先备份再原子写）
  python repair_catalog.py --home ... --app-root ...
返回码：0=无问题或已修复；1=存在问题且未修。
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import env_config as ec  # noqa: E402  统一环境探测（1.8.4 合并）

KEYS = (("experts", list), ("breeds", list), ("roster", dict), ("teams", list))


def targets(home: Path, app_root: Path | None) -> list[Path]:
    """扫数据目录与应用安装根下的 user-catalogs（走统一路径解析，去重）。"""
    dirs: list[Path] = [home / "user-catalogs"]
    if app_root:
        dirs.append(app_root / ".office-claw" / "user-catalogs")
    # 1.8.4：也纳入 env_config 探测到的 home（应对 --home 未传、数据目录非默认时）
    try:
        detected_home = Path(ec.probe(home, str(app_root) if app_root else None)["home"])
        dirs.append(detected_home / "user-catalogs")
    except Exception:  # noqa: BLE001  探测失败不影响显式路径
        pass
    out: list[Path] = []
    seen: set[str] = set()
    for d in dirs:
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                if ".bak" in p.name:
                    continue
                key = str(p.resolve()).lower()
                if key not in seen:
                    seen.add(key)
                    out.append(p)
    return out


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8")), None
    except Exception as e:  # noqa: BLE001
        return None, "%s: %s" % (type(e).__name__, e)


def write_atomic(p: Path, data) -> Path:
    bak = p.with_name(p.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(p, bak)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp)
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    json.loads(tmp.read_text(encoding="utf-8"))  # 回读自检
    os.replace(tmp, p)
    return bak


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", default=None)
    ap.add_argument("--app-root", default=None)
    ap.add_argument("--fix", action="store_true")
    a = ap.parse_args()

    home = Path(a.home).expanduser() if a.home else ec._default_home()
    app_root = Path(a.app_root).expanduser() if a.app_root else ec.app_root_for(home)
    print("数据目录：", home, "存在=", home.is_dir())
    print("安装根  ：", app_root or "未探测到（仅扫数据目录）")
    files = targets(home, app_root)
    if not files:
        print("!! 没找到 catalog 文件（--home / --app-root 指错？）")
        return 1

    bad = 0
    fixed = 0
    unparsable = 0
    for p in files:
        data, err = load(p)
        if err:
            print("[X] %s 无法解析：%s" % (p, err))
            print("    ↑ 解析失败补不了键：先用同目录 .bak-* 还原，或从正常 catalog 重建")
            unparsable += 1
            continue
        if not isinstance(data, dict):
            print("[X] %s 顶层不是对象（%s）" % (p, type(data).__name__))
            bad += 1
            continue
        missing = [k for k, t in KEYS if not isinstance(data.get(k), t)]
        if not missing:
            print("[OK] %s 四键齐备（experts=%s breeds=%s roster=%s teams=%s）" % (
                p, len(data.get("experts") or []), len(data.get("breeds") or []),
                len(data.get("roster") or {}), len(data.get("teams") or [])))
            continue

        bad += 1
        print("[!] %s 缺/类型错：%s" % (p, ", ".join(missing)))
        if "breeds" in missing:
            print("    ↑ 这一项会让应用启动主流程 g.breeds is not iterable，api exit 1")
        if a.fix:
            for k, t in KEYS:
                if not isinstance(data.get(k), t):
                    data[k] = t()
            bak = write_atomic(p, data)
            fixed += 1
            print("    已修复，备份：%s" % bak.name)

    print("=" * 60)
    if not bad and not unparsable:
        print("结论：全部 catalog 结构可安全启动")
        return 0
    if unparsable:
        print("结论：%d 个文件解析失败，补键无效；先用 .bak-* 还原或重建" % unparsable)
    if a.fix and fixed:
        print("结论：已修复 %d 个文件的键结构；重启验证（建议冷启动一次）" % fixed)
        return 0 if not unparsable else 1
    print("结论：%d 个问题文件；加 --fix 修复（会先备份）" % bad)
    return 1


if __name__ == "__main__":
    sys.exit(main())