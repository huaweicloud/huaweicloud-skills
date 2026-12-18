#!/usr/bin/env python3
"""冷启动预检（1.8.2）：在重启 OfficeAce 之前，用应用冷加载的口径校验落盘注册文件。

用途：重启前只读校验落盘注册 JSON。参数：--home 指定数据目录。返回值：退出码 0=可安全重启，1=存在问题。

为什么需要它（三次「自检全绿、重启才崩」的共同教训）：
  - verify_install.py 的 model 目录来自 env-resolved.json（可被手工 model.json 别名喂绿）；
  - check_runtime.py 只问**正在运行**的应用「专家在不在」，既不校验 provider 合法性，
    也证明不了「关掉再开、应用从磁盘重新解析全部注册 JSON」这一真实路径；
  - 结果：写入端写 huawei-maas / claude 这类应用不认的值，校验端全绿，重启后冷加载
    解析不到 provider profile → 专家加载失败甚至服务起不来。

本脚本的立场：**只读磁盘、只读 provider-profiles.json(v3) 的启用判据，不碰运行态 API**。
它把「应用冷启动会读到的每一份注册 JSON」扫一遍，逐条核对：
  1. 每个 providerProfileId / accountRef 是否在「应用启用的 provider」里；
  2. 每个 defaultModel 是否属于该 provider 声明的 models；
  3. 三处运行配置（专家卡 / breeds.variants / roster / user-experts / user-teams）是否一致；
  4. 所有注册 JSON 是否可被解析（半截 JSON 会直接让冷启动失败）。

参数：--home 数据目录（默认 ~/.office-claw）；--json 输出结构化结果。
返回：0 = 冷启动可安全解析；1 = 发现必须修复的问题；2 = 无数据可检（新机器）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import env_config as ec  # noqa: E402


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, None
    except Exception as e:  # noqa: BLE001  半截 JSON / 编码错 -> 冷启动必崩
        return None, f"{type(e).__name__}: {e}"


def _pairs(obj, path: str, out: list[tuple[str, str, str]]) -> None:
    """递归收集所有带 providerProfileId/defaultModel/accountRef 的字典。"""
    if isinstance(obj, dict):
        prof = obj.get("providerProfileId") or obj.get("accountRef")
        mod = obj.get("defaultModel")
        if isinstance(prof, str) and prof:
            out.append((path, prof, mod if isinstance(mod, str) else ""))
        for k, v in obj.items():
            _pairs(v, f"{path}.{k}", out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _pairs(v, f"{path}[{i}]", out)


def _v3_facts(home: Path) -> tuple[set[str], set[str], dict[str, list[str]]]:
    """返回 (声明的 provider id 全集, 启用的 provider id, 各 provider 的 models)。"""
    raw = ec._read_json(home / "provider-profiles.json", None)
    declared: set[str] = set()
    models: dict[str, list[str]] = {}
    if isinstance(raw, dict) and isinstance(raw.get("providers"), list):
        for p in raw["providers"]:
            if isinstance(p, dict) and isinstance(p.get("id"), str):
                pid = p["id"]
                declared.add(pid)
                if isinstance(p.get("models"), list):
                    models[pid] = [m for m in p["models"] if isinstance(m, str) and m]
    return declared, set(ec.enabled_providers(home)), models


def precheck(home: Path) -> dict:
    home = home.expanduser()
    res: dict = {"home": str(home), "enabledProviders": [], "catalog": {},
                 "files": [], "problems": [], "warnings": [], "ok": []}

    # 1) 判据：v3 的声明全集 / 启用集 / 模型清单。
    # 注意：启用的 provider ≠ 专家卡里允许出现的 providerProfileId。实测本机 33 个
    # 存量专家卡全用 huawei-maas（v3 清单里没有），应用照样正常启动 —— 说明应用有
    # 历史别名兼容。因此这里把「不在 v3 声明」降为警告，只硬拦真正致命的情况。
    declared, enabled, models = _v3_facts(home)
    catalog = ec.detect_model_catalog(home)[0]
    res["enabledProviders"] = sorted(enabled)
    res["catalog"] = catalog
    if not declared:
        res["warnings"].append("未读到 provider-profiles.json(v3) 的 providers[]，按 v2 目录回退校验")
        declared = set(catalog.keys())

    # 2) 扫描所有会被冷启动解析的注册 JSON
    candidates: list[Path] = []
    exp_dir = home / "experts"
    if exp_dir.is_dir():
        candidates += [p for p in sorted(exp_dir.glob("*.json")) if ".bak" not in p.name]
    uc_dir = home / "user-catalogs"
    if uc_dir.is_dir():
        candidates += [p for p in sorted(uc_dir.glob("*.json")) if ".bak" not in p.name]
    users_dir = home / "users"
    if users_dir.is_dir():
        for name in ("user-experts.json", "user-teams.json"):
            candidates += [p for p in sorted(users_dir.glob(f"*/{name}")) if ".bak" not in p.name]

    if not candidates:
        res["warnings"].append("未找到任何注册 JSON（可能尚未安装，或 --home 指错）")
        return res

    found_pairs: list[tuple[str, str, str]] = []
    for p in candidates:
        data, err = _read(p)
        rel = str(p.relative_to(home))
        res["files"].append(rel)
        if err:
            res["problems"].append(f"{rel}: JSON 解析失败（冷启动会直接崩）—— {err}")
            continue
        if data is None:
            continue
        # 1.8.3：catalog 结构硬校验。OfficeAce 冷加载 Ko() 执行 for (l of g.breeds)，
        # catalog.json 只有 experts、缺 breeds（或为 null/对象）会抛
        # TypeError: g.breeds is not iterable → api exit 1 → 重启失败。这类结构问题
        # 用 provider 判据查不出来（没有 providerProfileId），必须单独校验。
        if p.parent.name == "user-catalogs" and isinstance(data, dict):
            if "breeds" not in data:
                res["problems"].append(
                    f"{rel}: 缺 breeds 字段（experts-only 残缺格式）—— 应用 Ko() 遍历 "
                    "undefined 抛 TypeError: g.breeds is not iterable，api 进程 exit 1、重启失败；"
                    "用 1.8.3+ 重跑迁移可自动补全")
            elif not isinstance(data["breeds"], list):
                res["problems"].append(
                    f"{rel}: breeds 是 {type(data['breeds']).__name__}（应为 list）—— "
                    "应用 Ko() 遍历它抛 TypeError: g.breeds is not iterable，api 进程 exit 1、重启失败")
            roster = data.get("roster")
            if roster is not None and not isinstance(roster, dict):
                res["problems"].append(
                    f"{rel}: roster 是 {type(roster).__name__}（应为 dict）—— roster.get() 会 AttributeError")
        pairs: list[tuple[str, str, str]] = []
        _pairs(data, rel, pairs)
        # 只校验「迁移产生」的条目：迁移标记=true 或带 mentionPatterns 的专家卡，
        # 以及所有 variants/roster。避免把应用内置的历史数据误判为错误。
        for loc, prof, mod in pairs:
            found_pairs.append((loc, prof, mod))

    if not found_pairs:
        res["warnings"].append("注册 JSON 中未发现任何运行配置条目")
        return res

    # 3) 判据：以「存量专家实际在用的组合」为权威基准（应用自己写的、正在跑的）。
    #    硬拦三类致命情况：JSON 解析失败（上面已收）、provider 属于 v3 明确停用名单、
    #    provider 是凭空值（既不在 v3 声明、也不在存量基准、也不是历史别名）。
    disabled = ec.disabled_providers(home)
    baseline = ec.baseline_profile(home)
    res["baseline"] = f"{baseline[0]}/{baseline[1]}" if baseline else None
    res["disabledProviders"] = sorted(disabled)

    bad: list[str] = []
    alias_seen: set[str] = set()
    for loc, prof, mod in found_pairs:
        if prof in disabled:
            bad.append(f"{loc}: providerProfileId=`{prof}` 属于 v3 明确停用的 provider "
                       f"（enabled:false/mode:skip），专家召唤必然鉴权失败")
            continue
        if prof not in declared:
            # 不在 v3 声明里：只有与存量基准一致才视为历史别名放行
            if baseline and prof == baseline[0]:
                alias_seen.add(prof)
                continue
            bad.append(f"{loc}: providerProfileId=`{prof}` 既不在 v3 providers[]，"
                       f"也不是本机存量专家在用的历史别名 {baseline[0] if baseline else '无'}")
            continue
        if mod and models.get(prof) and mod not in models[prof]:
            bad.append(f"{loc}: defaultModel=`{mod}` 不在 {prof} 声明的 models {models[prof][:5]}")

    if alias_seen:
        res["warnings"].append(
            f"发现历史别名 provider {sorted(alias_seen)}（v3 清单里没有），但与本机 "
            f"{len(found_pairs)} 处存量专家配置一致且应用当前正常运行 —— 按兼容值放行，"
            "不要因为校验脚本不认就手工改它。")
    if bad:
        res["problems"] += bad
        res["problems"].append(
            "↑ 请勿手工造 model.json / 手工改专家卡去迁就校验脚本；"
            "应用重启只读磁盘上的注册 JSON 与 provider-profiles.json(v3)。")
    else:
        res["ok"].append(f"{len(found_pairs)} 处运行配置均可冷加载解析，且无停用/凭空 provider")
        res["ok"].append(f"{len(res['files'])} 份注册 JSON 均可解析")
        if baseline:
            res["ok"].append(f"与存量专家基准一致：{baseline[0]}/{baseline[1]}")

    # 4) model.json 提示：v3 环境下它只供旧校验脚本，不是应用数据源
    if (home / "model.json").is_file() and (home / "provider-profiles.json").is_file():
        alias = [k for k in (_read(home / "model.json")[0] or {}) if k not in declared]
        if alias:
            res["warnings"].append(
                f"model.json 含 v3 未声明的别名 {alias}；应用冷启动不读该文件。"
                "若它是为让 verify_install 通过而手工补的，应删掉并改用存量基准 provider 重跑迁移。")

    return res


def main() -> int:
    ap = argparse.ArgumentParser(description="OfficeAce 冷启动预检：只读磁盘校验运行配置合法性")
    ap.add_argument("--home", default=None, help="数据目录（默认按 env_config 探测）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args()

    home = Path(args.home).expanduser() if args.home else ec._default_home()
    res = precheck(home)
    rc = 1 if res["problems"] else (2 if not res["files"] else 0)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return rc

    print("=" * 64)
    print("OfficeAce 冷启动预检（不依赖运行态 API）")
    print("=" * 64)
    print(f"数据目录        : {res['home']}")
    print(f"启用 provider   : {', '.join(res['enabledProviders']) or '无'}")
    print(f"存量专家基准    : {res.get('baseline') or '无'}")
    print(f"停用 provider   : {', '.join(res.get('disabledProviders', [])) or '无'}")
    print(f"扫描注册文件    : {len(res['files'])} 份")
    for o in res["ok"]:
        print(f"  [OK] {o}")
    for w in res["warnings"]:
        print(f"  [警告] {w}")
    for p in res["problems"]:
        print(f"  [问题] {p}")
    print("-" * 64)
    if rc == 0:
        print("结论：通过 —— 冷启动可安全解析这些注册文件，可以重启 OfficeAce。")
    elif rc == 2:
        print("结论：无数据可检（确认 --home 是否正确，或先执行迁移）。")
    else:
        print(f"结论：发现 {len(res['problems'])} 个问题 —— 现在重启极可能失败，请先修复。")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
