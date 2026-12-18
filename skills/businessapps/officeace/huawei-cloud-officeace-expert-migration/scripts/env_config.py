#!/usr/bin/env python3
"""OfficeAce 环境自适应探测与路径回填（1.8.0）。

用途：探测安装目录并回填路径占位符。参数：--home/--app-root/--print/--refresh。返回值：退出码 0=成功。

背景（为什么要这一层）：
  1.7.x 把关键路径写死在脚本里：应用技能库 `<app-root>/.office-claw/skills`、
  运行配置 `~/.office-claw/model.json`。真实环境（实测 build 1.9.0）的要点：
    - 安装根目录可能在 AppData 下，而不是 `~/OfficeAce` 兄弟目录，`find_app_root()` 探测不到；
    - 运行配置可能是 `~/.office-claw/provider-profiles.json`（version 3），`model.json` 可不存在；
    - **关键纠错（1.8.4）**：`<app-root>/office-claw-skills` 是应用「内置技能」目录，
      不是迁移写入目标——它随安装分发、只读；1.8.0~1.8.3 误判它为"新版技能库"，
      导致写入内置目录、应用从 `.office-claw/skills` 读不到。实测证据：应用 API 的
      `EM.startWatchers` 监视 `<app-root>/.office-claw/skills`，已迁移专家也都在那。
      正确判据：**capabilities.json / installed-skills.json 所在的 `.office-claw` 目录，
      其同级 `skills` 才是应用真正读的用户技能库**。
  结果：脚本写入端与它自己的 verify 共用同一套旧路径，自检全绿，但应用从新路径读不到 →
  重启后崩溃。1.7.6 只修了原子写，没修路径模型。

本模块的做法（迁移前探测 → 回填 → 迁移）：
  1. probe() 从多处证据链探测本机真实安装根、技能库目录、配置来源、模型目录；
  2. 结果写入 OfficeAce 数据目录 .office-claw/env-resolved.json，原子写 + 备份，不污染版本化技能目录；
  3. 所有迁移/校验脚本通过 paths() / model_catalog() 读取回填结果，不再写死路径；
  4. env-resolved.json 不存在或字段缺失时，回退到 1.7.x 的旧逻辑，保证向后兼容。

1.8.2 追加（判据修正）：
  - v3 的 providers[] 只是「候选清单」，须按 bootstrapBindings 的 enabled / mode:skip
    与 activeProfileId 过滤出**应用真正启用**的 provider，才可作为运行配置写入；
  - v3 已给出可用组合时不再混入 model.json 的历史别名（huawei-maas 等）——旧版
    把 model.json 别名喂进校验目录，造成「校验全绿、应用冷启动不认」的自证闭环；
  - schema 升到 officeace-env/v2：旧回填文件（含错误 catalog）自动失效、强制重探；
  - 新增 cold_precheck.py：不依赖运行态 API，冷启动前直接扫注册文件校验 provider。

CLI：
  python env_config.py                      # 探测并回填，打印摘要
  python env_config.py --print              # 只打印，不写盘
  python env_config.py --home <dir>         # 指定数据目录
  python env_config.py --app-root <dir>     # 指定安装根（最高优先级）
  python env_config.py --json               # JSON 输出（供脚本/UI 消费）
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import urllib.parse
import sys
import time
from pathlib import Path

RESOLVED_NAME = "env-resolved.json"
BACKUP_KEEP = 5


# ---------------------------------------------------------------- 基础工具

def skill_root() -> Path:
    """本模块位于 <skill>/scripts/env_config.py，返回 <skill> 根目录。"""
    return Path(__file__).resolve().parent.parent


def resolved_file(home: Path | None = None) -> Path:
    """缓存属于 OfficeAce 数据目录，绝不写入版本化技能目录。"""
    h = Path(home or _default_home()).expanduser()
    return h / ".office-claw" / RESOLVED_NAME


def _read_json(p: Path | str, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _atomic_write(p: Path, data: dict) -> None:
    """同目录临时文件 + os.replace，避免半截 JSON（重启加载必读的配置）。"""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def load(home: Path | None = None) -> dict | None:
    """读取当前数据目录的缓存；不存在、损坏或 home 不匹配返回 None。"""
    expected = Path(home or _default_home()).expanduser().resolve()
    d = _read_json(resolved_file(expected), None)
    if not isinstance(d, dict) or d.get("schema") != "officeace-env/v2":
        return None
    try:
        if Path(d.get("home") or expected).expanduser().resolve() != expected:
            return None
    except OSError:
        return None
    return d


def save(cfg: dict, home: Path | None = None) -> Path:
    """写盘并保留最近若干备份，返回写入路径。"""
    h = Path(home or cfg.get("home") or _default_home()).expanduser()
    p = resolved_file(h)
    if p.is_file():
        bak = p.with_name(f"{RESOLVED_NAME}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(p, bak)
        _prune_backups(p)
    cfg = dict(cfg)
    cfg["schema"] = "officeace-env/v2"
    cfg["resolvedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _atomic_write(p, cfg)
    return p


def _prune_backups(p: Path) -> None:
    baks = sorted(p.parent.glob(f"{p.name}.bak-*"))
    for old in baks[:-BACKUP_KEEP]:
        try:
            old.unlink()
        except (OSError, SystemExit):
            # 宿主可能通过 SystemExit 执行批量删除保护；备份清理失败不应阻断配置保存。
            pass


# ---------------------------------------------------------------- 探测

def _default_home() -> Path:
    return Path(os.environ.get("OFFICEACE_HOME", "~/.office-claw")).expanduser()


def normalize_api_base(base: str) -> str:
    """只允许回环 API；把监听地址 0.0.0.0 归一为可连接的 127.0.0.1。"""
    value = str(base or "").strip().rstrip("/")
    parts = urllib.parse.urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("API 地址必须是完整的 http/https URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError("API 地址不得包含用户名或密码")
    host = parts.hostname.lower()
    if host in ("0.0.0.0", "localhost"):
        host = "127.0.0.1"
    try:
        if not ipaddress.ip_address(host).is_loopback:
            raise ValueError("API 地址必须指向本机回环地址")
    except ValueError as exc:
        raise ValueError("API 地址必须指向本机回环地址") from exc
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ValueError("API 地址不得包含路径、查询参数或片段")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("API 端口非法") from exc
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    return urllib.parse.urlunsplit((parts.scheme, netloc, "", "", ""))


def _detect_api_base(home: Path) -> tuple[str, str]:
    """探测应用本地 API 地址（1.8.1：去掉写死的 3004 单点假设）。

    证据优先级：环境变量 OFFICEACE_API_BASE > 启动日志里的监听地址 > 默认 3004。
    与端口写死相比，换端口/换绑定地址时不再静默降级为"APP 不可用"。
    """
    env_base = os.environ.get("OFFICEACE_API_BASE")
    if env_base:
        return normalize_api_base(env_base), "环境变量 OFFICEACE_API_BASE"
    # 启动日志里会出现多个地址（历史端口 + 当前端口 + 无关的 MCP 端口）。
    # 按出现频次取主端口：当前前端 URL 与 /api/* 调用会反复打印同一地址，频次远高于残留旧端口。
    for log in (home / "logs" / "desktop-launcher.log",
                home / "logs" / "startup.log"):
        try:
            text = log.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = re.findall(r"https?://(?:127\.0\.0\.1|localhost|0\.0\.0\.0):\d+", text)
        if m:
            from collections import Counter
            top = Counter(m).most_common(1)[0][0]
            return normalize_api_base(top), f"启动日志 {log.name}（{len(m)} 次采样，取最高频）"
    return "https://127.0.0.1:3004", "默认值（未探测到日志证据）"


def _looks_like_app_root(p: Path) -> bool:
    """目录像不像 OfficeAce 安装根：有 exe / 技能库 / 能力表任一即可。"""
    if not p.is_dir():
        return False
    for probe in ("OfficeAce.exe", "office-claw-skills", ".office-claw" / Path("capabilities.json")):
        if (p / probe).exists():
            return True
    return False


def _roots_from_known(home: Path) -> list[Path]:
    out: list[Path] = []
    for name in ("known-project-roots.json", "project-roots.json"):
        raw = _read_json(home / name, None)
        if isinstance(raw, list):
            out += [Path(x).expanduser() for x in raw if isinstance(x, str) and x.strip()]
        elif isinstance(raw, dict):
            for key in ("roots", "projectRoots", "paths"):
                v = raw.get(key)
                if isinstance(v, list):
                    out += [Path(x).expanduser() for x in v if isinstance(x, str) and x.strip()]
    return out


_LOG_ROOT_RE = re.compile(r"projectRoot resolved to\s+(.+?)\s*$")
_LOG_DATA_RE = re.compile(r'"backendDataRoot"\s*:\s*"([^"]+)"')


def _roots_from_log(home: Path) -> list[Path]:
    out: list[Path] = []
    log = home / "logs" / "desktop-launcher.log"
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:  # noqa: BLE001
        return out
    for line in reversed(lines[-400:]):
        m = _LOG_ROOT_RE.search(line)
        if m:
            raw = m.group(1).strip().strip('"')
            try:
                out.append(Path(raw).expanduser())
            except OSError:  # noqa: BLE001
                pass
            break
    for line in reversed(lines[-400:]):
        m = _LOG_DATA_RE.search(line)
        if m:
            out.append(Path(m.group(1)).expanduser())
            break
    return out


def _candidate_roots(home: Path) -> list[Path]:
    cands: list[Path] = []
    # 1) 环境变量（运维显式指定，优先级最高）
    for env in ("OFFICEACE_APP_ROOT", "ESM_APP_ROOT", "OFFICEACE_ROOT"):
        v = os.environ.get(env, "").strip()
        if v:
            cands.append(Path(v).expanduser())
    # 2) 本机记录的已知安装根（新版装到 AppData 时靠它）
    cands += _roots_from_known(home)
    # 3) 启动日志里的 projectRoot / backendDataRoot
    cands += _roots_from_log(home)
    # 4) 传统位置兜底
    cands += [
        home.parent / "OfficeAce",
        home / "OfficeAce",
        Path.home() / "OfficeAce",
        Path.home() / "AppData" / "Local" / "Programs" / "OfficeAce",
        Path("C:/Program Files/OfficeAce"),
        Path("C:/Program Files (x86)/OfficeAce"),
    ]
    seen: set[str] = set()
    uniq: list[Path] = []
    for c in cands:
        try:
            key = str(c.resolve()).lower()
        except OSError:  # noqa: BLE001
            key = str(c).lower()
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq


def detect_app_root(home: Path, hint: str | None = None) -> tuple[Path | None, list[str]]:
    """探测安装根。返回 (root, 证据)。hint 来自 --app-root，最高优先级。"""
    evidence: list[str] = []
    if hint:
        p = Path(hint).expanduser()
        evidence.append(f"显式 --app-root={p}")
        return (p if p.is_dir() else None), evidence
    ranked: list[tuple[int, Path, str]] = []
    for c in _candidate_roots(home):
        if _looks_like_app_root(c):
            score = 0
            why = []
            if (c / "office-claw-skills").is_dir():
                score += 4
                why.append("office-claw-skills")
            if (c / ".office-claw" / "capabilities.json").is_file():
                score += 3
                why.append(".office-claw/capabilities.json")
            if (c / "OfficeAce.exe").is_file():
                score += 2
                why.append("OfficeAce.exe")
            ranked.append((score, c, "+".join(why) or "目录存在"))
    if not ranked:
        evidence.append("未找到可信安装根（候选均不满足 exe/技能库/能力表）")
        return None, evidence
    ranked.sort(key=lambda x: (-x[0], str(x[1])))
    score, root, why = ranked[0]
    evidence.append(f"选中 {root}（score={score}, 命中 {why}）")
    for s, c, w in ranked[1:]:
        evidence.append(f"  候选 {c}（score={s}, {w}）")
    return root, evidence


def _enabled_provider_ids(raw: dict, by_id: dict[str, list[str]]) -> tuple[set[str], list[str]]:
    """从 provider-profiles.json(v3) 推导「应用真正启用」的 provider id。

    1.8.2：providers[] 只是**可配置的候选清单**，不等于可用。大量内置 provider
    （claude/codex/gemini/opencode）在 bootstrapBindings 里是 enabled:false + mode:skip，
    即列了但没绑定凭据。1.8.1 把整表当可用组合，导致 detect_runtime_profile 选中
    claude/claude-opus-4-6[1m] 写进专家卡，应用冷启动解析不到 → 召唤失败/服务起不来。

    判据（与运行应用 /api/providers 的口径一致）：
      - activeProfileId 非空且指向存在的 provider → 启用；
      - bootstrapBindings 中 enabled:true 且 mode != skip 的项：优先取其 accountRef
        指向的 provider，否则取 key 本身（若恰为 provider id）；
      - kind=api_key 且 authType=api_key 的非 builtin provider 视为已配置账号（兜底）。
    """
    reasons: list[str] = []
    enabled: set[str] = set()

    active = raw.get("activeProfileId")
    if isinstance(active, str) and active in by_id:
        enabled.add(active)
        reasons.append(f"activeProfileId={active}")

    bindings = raw.get("bootstrapBindings")
    if isinstance(bindings, dict):
        for key, b in bindings.items():
            if not isinstance(b, dict) or b.get("enabled") is not True:
                continue
            if str(b.get("mode", "")).lower() == "skip":
                continue
            ref = b.get("accountRef")
            if isinstance(ref, str) and ref in by_id:
                enabled.add(ref)
                reasons.append(f"binding {key}=enabled → {ref}")
            elif str(key) in by_id:
                enabled.add(str(key))
                reasons.append(f"binding {key}=enabled")

    for prov in raw.get("providers", []):
        if not isinstance(prov, dict):
            continue
        pid = prov.get("id")
        if (isinstance(pid, str) and pid in by_id
                and prov.get("kind") == "api_key"
                and prov.get("authType") == "api_key"
                and not prov.get("builtin")):
            if pid not in enabled:
                reasons.append(f"api_key 账号 {pid}")
            enabled.add(pid)

    return enabled, reasons


def detect_model_catalog(home: Path) -> tuple[dict[str, list[str]], str, list[str]]:
    """返回 (catalog, source, evidence)。1.8.2：v3 只收录启用的 provider。

    v3 命中时**不再**用 model.json 补充 provider（应用只读 v3；model.json 里的
    huawei-maas 之类历史别名会把校验喂绿、把专家卡写错，是 1.8.1 事故的另一半）。
    model.json 仅当 v3 完全解析不出可用组合时作为 v2 回退。
    """
    evidence: list[str] = []
    catalog: dict[str, list[str]] = {}
    source = "none"

    pp = home / "provider-profiles.json"
    raw = _read_json(pp, None)
    if isinstance(raw, dict) and raw.get("version") == 3 and isinstance(raw.get("providers"), list):
        by_id: dict[str, list[str]] = {}
        for prov in raw["providers"]:
            if not isinstance(prov, dict):
                continue
            pid = prov.get("id")
            models = prov.get("models")
            if isinstance(pid, str) and pid and isinstance(models, list):
                ids = [m for m in models if isinstance(m, str) and m]
                if ids:
                    by_id[pid] = ids

        enabled, reasons = _enabled_provider_ids(raw, by_id)
        skipped = [p for p in by_id if p not in enabled]
        if enabled:
            # 按「activeProfileId / api_key 账号」优先排序，让 next(iter(catalog)) 选中真实账号
            order = [p for p in by_id if p in enabled]
            for pid in order:
                catalog[pid] = by_id[pid]
            source = "provider-profiles.json(v3,enabled-only)"
            evidence.append(f"{pp.name}: 声明 {len(by_id)} 个 provider，启用 {len(enabled)} 个："
                            f"{sorted(enabled)}")
            evidence.append(f"  启用依据：{'; '.join(reasons) or 'api_key 账号'}")
            if skipped:
                evidence.append(f"  已排除未绑定/skip：{skipped}")
        else:
            # 探测不到启用状态时保守收录全部并显式告警，避免误伤旧版结构
            catalog = dict(by_id)
            source = "provider-profiles.json(v3,unfiltered)"
            evidence.append(f"{pp.name}: 未解析出 bootstrapBindings 启用项，保守收录 "
                            f"{len(catalog)} 个 provider（请人工确认）")

    # model.json 仅作 v2 回退；v3 已给出可用组合时绝不混入其 provider 别名
    if not catalog:
        mj = home / "model.json"
        raw2 = _read_json(mj, None)
        if isinstance(raw2, dict):
            for pid, models in raw2.items():
                if not isinstance(models, list):
                    continue
                ids = [m.get("id") if isinstance(m, dict) else m for m in models]
                ids = [m for m in ids if isinstance(m, str) and m]
                if ids:
                    catalog.setdefault(str(pid), [])
                    for m in ids:
                        if m not in catalog[str(pid)]:
                            catalog[str(pid)].append(m)
            if catalog:
                source = "model.json(v2-fallback)"
                evidence.append(f"{mj.name}: v3 无可用组合，回退读取 {len(catalog)} 个 provider")

    if not catalog:
        evidence.append("两处配置都未解析出可用模型组合")
    return catalog, source, evidence


def disabled_providers(home: Path | None = None) -> set[str]:
    """v3 里明确未绑定/停用的 provider id（1.8.2）。

    bootstrapBindings 的 key 对应 provider 的 client/protocol/id；enabled:false 或
    mode:skip 的项所关联的 provider 即为「列了但没凭据」。claude/codex/gemini/opencode
    都属于这一类，绝不能写进专家卡的 providerProfileId。
    """
    h = (home or _default_home()).expanduser()
    raw = _read_json(h / "provider-profiles.json", None)
    if not (isinstance(raw, dict) and isinstance(raw.get("providers"), list)):
        return set()
    bindings = raw.get("bootstrapBindings")
    if not isinstance(bindings, dict):
        return set()
    off = {k for k, v in bindings.items()
           if isinstance(v, dict) and (v.get("enabled") is not True or v.get("mode") == "skip")}
    out: set[str] = set()
    for p in raw["providers"]:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            continue
        keys = {p.get("client"), p.get("protocol"), p["id"]}
        if keys & off:
            out.add(p["id"])
    return out - set(enabled_providers(h))


def baseline_profile(home: Path | None = None) -> tuple[str, str] | None:
    """本机存量专家里出现次数最多的 (providerProfileId, defaultModel)。

    这是「应用真正接受什么值」的最强证据：这些卡是应用自己写的、且正在正常运行
    （本机 33 个、另一台 83 个预置专家都用 huawei-maas，而 v3 的 providers[] 里
    根本没有这个 id）。用于覆盖 v3 静态声明的盲区。
    """
    import collections
    h = (home or _default_home()).expanduser()
    pairs: list[tuple[str, str]] = []
    for p in sorted((h / "experts").glob("*.json")) + sorted((h / "users").glob("*/user-experts.json")):
        if ".bak" in p.name:
            continue
        d = _read_json(p, None)
        items = d.get("experts", []) if isinstance(d, dict) else (d if isinstance(d, list) else [])
        for e in items:
            if isinstance(e, dict):
                prof, mod = e.get("providerProfileId"), e.get("defaultModel")
                if isinstance(prof, str) and prof and isinstance(mod, str) and mod:
                    pairs.append((prof, mod))
    # 也读专家卡本体（experts/*.json 是单卡 dict，不是 {"experts":[]}）
    for p in sorted((h / "experts").glob("*.json")):
        if ".bak" in p.name:
            continue
        d = _read_json(p, None)
        if isinstance(d, dict) and d.get("providerProfileId") and d.get("defaultModel"):
            pairs.append((d["providerProfileId"], d["defaultModel"]))
    if not pairs:
        return None
    disabled = disabled_providers(h)
    pairs = [x for x in pairs if x[0] not in disabled]
    return collections.Counter(pairs).most_common(1)[0][0] if pairs else None


def enabled_providers(home: Path | None = None) -> list[str]:
    """应用真正启用的 provider id（1.8.2，供冷启动预检使用）。

    v3 环境下按 bootstrapBindings/activeProfileId/api_key 账号推导；无法判定时
    回退到 catalog 的键集合（并标注为未过滤），保证旧机器不误伤。
    """
    h = (home or _default_home()).expanduser()
    pp = h / "provider-profiles.json"
    raw = _read_json(pp, None)
    if isinstance(raw, dict) and raw.get("version") == 3 and isinstance(raw.get("providers"), list):
        by_id: dict[str, list[str]] = {}
        for prov in raw["providers"]:
            if isinstance(prov, dict) and isinstance(prov.get("id"), str) and isinstance(prov.get("models"), list):
                by_id[prov["id"]] = [m for m in prov["models"] if isinstance(m, str) and m]
        enabled, _ = _enabled_provider_ids(raw, by_id)
        if enabled:
            return sorted(enabled)
    return sorted(detect_model_catalog(h)[0].keys())


def _pick_existing(cands: list[Path]) -> Path | None:
    for p in cands:
        if p.is_file():
            return p
    return None


def probe(home: Path | None = None, app_root_hint: str | None = None) -> dict:
    """执行完整探测，返回可回填的配置字典（不写盘）。"""
    home = (home or _default_home()).expanduser()
    evidence: list[str] = [f"数据目录 home={home}"]
    root, root_ev = detect_app_root(home, app_root_hint)
    evidence += root_ev
    catalog, model_source, model_ev = detect_model_catalog(home)
    evidence += model_ev
    api_base, api_ev = _detect_api_base(home)
    evidence.append(f"API 地址 {api_base}（{api_ev}）")

    # 布局判定与技能库目录（1.8.4 纠错）
    # 应用真正读的用户技能库 = 注册文件(capabilities/installed-skills)所在的
    # `.office-claw` 目录的同级 `skills`。`<app-root>/office-claw-skills` 是应用
    # 内置技能（随安装分发、只读），绝不能当迁移写入目标。
    # 判别优先级：注册文件 + skills 同时存在 > 仅注册文件(推断) > 老式 home/skills。
    reg_dir = (root / ".office-claw") if root else None
    reg_exists = bool(reg_dir and (
        (reg_dir / "capabilities.json").is_file()
        or (reg_dir / "installed-skills.json").is_file()
    ))
    user_skills = (reg_dir / "skills") if reg_dir else None
    if reg_exists and user_skills and user_skills.is_dir():
        layout = "app-data"          # 注册文件与用户技能库都在安装根的 .office-claw 下
        skills_store = user_skills
        evidence.append(f"技能库判定：注册文件同级 skills（{user_skills}）——应用 watcher 实际扫描路径")
    elif reg_exists and user_skills:
        layout = "app-data"
        skills_store = user_skills   # 注册文件在但 skills 未建，写入即创建
        evidence.append(f"技能库判定：注册文件同级 skills（目录待创建，{user_skills}）")
    elif root and (root / "office-claw-skills").is_dir():
        # 兜底：没有 .office-claw 注册文件时，才可能是纯内置技能布局；
        # 但 office-claw-skills 通常只读，仍警告可能写错。
        layout = "builtin-fallback"
        skills_store = root / "office-claw-skills"
        evidence.append("技能库判定：仅找到内置 office-claw-skills，无注册文件佐证——"
                        "可能写错目录，建议 --app-root 指向含 .office-claw/capabilities.json 的安装根")
    else:
        layout = "home"
        skills_store = home / "skills"

    # 能力表：一律优先注册文件所在的 .office-claw（真实被应用读取的那份）
    cap_cands = [
        (reg_dir / "capabilities.json") if reg_dir else None,
        (root / "office-claw-skills" / "capabilities.json") if root else None,
        (root / "capabilities.json") if root else None,
    ]
    cap_cands = [c for c in cap_cands if c is not None]
    caps = _pick_existing(cap_cands) or (
        reg_dir / "capabilities.json" if reg_dir else home / "capabilities.json"
    )

    # 应用侧 installed-skills：探测真实存在的（排除 .bak）
    inst_app = None
    if root:
        for p in sorted(root.glob("**/installed-skills.json")):
            if ".bak" not in p.name:
                inst_app = p
                break
    if inst_app is None:
        inst_app = (root / ".office-claw" / "installed-skills.json"
                    if root else home / "installed-skills.json")

    cfg = {
        "schema": "officeace-env/v2",
        "layout": layout,
        "home": str(home),
        "appRoot": str(root) if root else None,
        "skillsStore": str(skills_store),
        "homeSkills": str(home / "skills"),
        "capabilities": str(caps),
        "installedSkillsApp": str(inst_app),
        "installedSkillsMirror": str(home / ".office-claw" / "installed-skills.json"),
        "modelSource": model_source,
        "modelCatalog": catalog,
        "enabledProviders": enabled_providers(home),
        "apiBase": api_base,
        "evidence": evidence,
        "appRootFound": bool(root),
    }
    return cfg


def probe_and_save(home: Path | None = None, app_root_hint: str | None = None) -> tuple[dict, Path]:
    cfg = probe(home, app_root_hint)
    return cfg, save(cfg, home=home or Path(cfg["home"]))


def resolve(home: Path | None = None, app_root_hint: str | None = None,
            refresh: bool = False) -> dict:
    """迁移前调用：优先用已回填配置，缺失/显式刷新时重新探测并写盘。"""
    cfg = None if refresh else load(home)
    if cfg is not None and (home is not None or app_root_hint):
        # 显式指定 home / --app-root 时以本次输入为准重探，避免旧回填覆盖。
        cfg = None
    if cfg is None:
        cfg, _ = probe_and_save(home, app_root_hint)
    return cfg


# ---------------------------------------------------------------- 供脚本消费的访问器

def paths(cfg: dict | None = None, home: Path | None = None,
          app_root_hint: str | None = None) -> dict[str, Path]:
    """返回所有关键路径（Path）。显式 home/app-root 优先于本机缓存。"""
    if cfg is None:
        if home is not None or app_root_hint:
            cfg = probe(home, app_root_hint)
        else:
            cfg = load(home) or probe(home, app_root_hint)
    h = Path(cfg.get("home") or _default_home()).expanduser()
    ar = cfg.get("appRoot")
    app_root = Path(ar).expanduser() if ar else None
    return {
        "home": h,
        "app_root": app_root,
        "skills_store": Path(cfg["skillsStore"]).expanduser(),
        "home_skills": Path(cfg.get("homeSkills") or (h / "skills")).expanduser(),
        "capabilities": Path(cfg["capabilities"]).expanduser(),
        "installed_skills_app": Path(cfg["installedSkillsApp"]).expanduser(),
        "installed_skills_mirror": Path(cfg.get("installedSkillsMirror") or
                                        (h / ".office-claw" / "installed-skills.json")).expanduser(),
        "experts": h / "experts",
        "user_catalog": h / "user-catalogs" / "catalog.json",
    }


def _ctx(home: Path | None = None, app_root=None) -> dict[str, Path]:
    """内部：拿到路径表。优先已回填配置，其次现场探测（均不重复写盘）。"""
    hint = str(app_root) if app_root else None
    if home is not None or app_root is not None:
        cfg = probe(home, hint)
    else:
        cfg = load(home) or probe(home, hint)
    return paths(cfg, home=home, app_root_hint=hint)


def app_root_for(home: Path | None = None, app_root=None) -> Path | None:
    """替代旧 find_app_root：返回探测到的安装根（--app-root 优先）。"""
    if app_root:
        return Path(app_root).expanduser()
    return _ctx(home, app_root)["app_root"]


def app_skills(home: Path | None = None, app_root=None) -> Path:
    """应用实际扫描的用户技能库（注册文件同级的 .office-claw/skills）。

    注意：不是 office-claw-skills（那是应用内置只读技能目录）。
    """
    return _ctx(home, app_root)["skills_store"]


def app_capabilities(home: Path | None = None, app_root=None) -> Path:
    return _ctx(home, app_root)["capabilities"]


def app_installed_skills(home: Path | None = None, app_root=None) -> Path:
    return _ctx(home, app_root)["installed_skills_app"]


def home_skills(home: Path | None = None, app_root=None) -> Path:
    return _ctx(home, app_root)["home_skills"]


def api_base(cfg: dict | None = None, home: Path | None = None) -> str:
    """应用本地 API 地址：优先 env-resolved.json，其次现场探测，最后默认 3004。"""
    cfg = cfg or load(home)
    if cfg and cfg.get("apiBase"):
        return normalize_api_base(str(cfg["apiBase"]))
    h = (home or _default_home()).expanduser()
    return _detect_api_base(h)[0]


def model_catalog(cfg: dict | None = None, home: Path | None = None) -> dict[str, list[str]]:
    """运行配置判据的数据源：优先 env-resolved.json，回退现场探测 v3/v2。"""
    cfg = cfg or load(home)
    if cfg and isinstance(cfg.get("modelCatalog"), dict) and cfg["modelCatalog"]:
        return cfg["modelCatalog"]
    h = (home or _default_home()).expanduser()
    return detect_model_catalog(h)[0]


_LAYOUT_LABEL = {
    "app-data": "用户技能库（注册文件同级，应用实际扫描）",
    "builtin-fallback": "仅找到内置技能目录——可疑，可能写错",
    "home": "用户数据目录 skills",
    "new": "旧判据·内置技能目录（1.8.4 已废弃）",
    "legacy": "旧判据（1.8.4 已废弃）",
}


def describe(cfg: dict) -> str:
    lines = [
        "OfficeAce 环境自适应探测结果：",
        f"  布局      : {cfg.get('layout')}（{_LAYOUT_LABEL.get(cfg.get('layout'), '未知')}）",
        f"  安装根    : {cfg.get('appRoot') or '未找到'}",
        f"  技能库    : {cfg.get('skillsStore')}",
        f"  能力表    : {cfg.get('capabilities')}",
        f"  模型配置  : {cfg.get('modelSource')}",
        f"  可用组合  : " + ", ".join(
            f"{k}/{v[0]}" for k, v in (cfg.get('modelCatalog') or {}).items()
        )[:200],
        "  证据链    :",
    ]
    lines += [f"    - {e}" for e in cfg.get("evidence", [])]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="探测 OfficeAce 安装环境并回填 env-resolved.json")
    ap.add_argument("--home", default=None, help="OfficeAce 数据目录（默认 ~/.office-claw）")
    ap.add_argument("--app-root", default=None, help="应用安装根（最高优先级）")
    ap.add_argument("--print", action="store_true", dest="only_print", help="只打印，不写盘")
    ap.add_argument("--refresh", action="store_true", help="强制重新探测并覆盖回填")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    home = Path(args.home).expanduser() if args.home else None
    if args.only_print:
        cfg = probe(home, args.app_root)
    else:
        cfg = resolve(home, args.app_root, refresh=args.refresh)
    if args.json:
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
    else:
        print(describe(cfg))
        if not args.only_print:
            print(f"\n已回填：{resolved_file(home)}")
    if not cfg.get("appRootFound"):
        print("\n警告：未找到可信安装根，请在 SKILL.md 指引下用 --app-root 显式指定后重跑。",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
